"""
direct_solve_flow.py
====================
試行中の流れ（直接解く → 検索 → 分割）のうち，S0 と S1 をつなぐ（2026-12-06〜）。
docs/research_context.md の「試行中の方針」。改訂案（2026-12-07〜）の S1〜S4 は，このファイルの後半にある。

    S0: 目標の要素を取り出す。問題分割第2版の呼び出し 1（IRW）をそのまま使い，
        IR に objective_card.objective_elements を追加する。続いてコードが
        objective_card.contradiction_sentences を追加する（問題分割と同じ処理）。
        目標の要素が 0 件なら，やり直す（上限 2 回）。それでも 0 件ならエラーで止める。
        （要件①の LLM の判定はフィルターと一緒に作るので，ここではまだ行わない）
    S1: IR（S0 の後）を直接解き，候補ごとに点検して，最もよい候補で次の段階を決める。
        すべて ○ → done，× がある → split（S3 へ），△ だけ → search（S2 へ）。

保存するもの（out_dir の下）:
    ir_s0.json          S0 の後の IR（divergence_log に S0・S1 の記録を足したもの）
    ir_copy_check.json  S0 の呼び出しの照合の記録（全試行の生の出力）
    direct_solve.json   S1 の候補・点検の全判定・最もよい候補・次の段階
    direct_solve.md     人が読むための要約
直接解いた解決策は IR には入れない（検索・分割に渡さないため。考え方 3）。
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

from config import AppConfig
from direct_solver import solution_text, solve_directly
from ir_loader import normalize_objective_card
from ir_passthrough import (
    IRCopyError,
    append_divergence_log,
    divergence_log_entry,
    new_copy_check,
    now,
    run_ir_call,
)
from problem_decomposer_v2 import (
    OBJECTIVE_ELEMENTS_PATH,
    PROCESS_GOALS,
    PROCESS_SENTENCES,
    SENTENCES_PATH,
    V2Flags,
    _parse_elements,
    build_goal_prompt,
    split_sentences,
    with_contradiction_sentences,
)
from solution_inspector import (
    KIND_FEASIBILITY,
    MARK_NG,
    MARK_OK,
    MARK_UNSURE,
    best_candidate,
    inspect_solution,
    inspection_items,
)

PROCESS_SOLVE = "direct_solve/solve"
PROCESS_INSPECT = "direct_solve/inspect"
PROCESS_GOAL_CHECK = "problem_decomposition/goal_check"   # 要件①（J1）の判定（S3）
S0_MAX_RETRIES = 2
S3_MAX_REDO = 2   # 条件・様子だけの目標の要素があったときの，取り出しのやり直しの上限
S4_MAX_REDO = 2   # 使える分割軸がなかったときの，分割のやり直しの上限


class FlowError(Exception):
    """試行中の流れの処理の失敗（エラーで止める ✖）。"""


def run_s0(ir_record: Dict[str, Any], client, config: AppConfig,
           copy_check: Dict[str, Any], max_retries: int = S0_MAX_RETRIES) -> Dict[str, Any]:
    """S0: 目標の要素と contradiction の文を IR に追加して返す。config は for_decomposition() 済み。"""
    card_dict = ir_record.get("objective_card")
    if not isinstance(card_dict, dict):
        raise FlowError("最上位に objective_card がある IR だけを扱います。")
    if any(k in card_dict for k in ("objective_elements", "contradiction_sentences")):
        raise FlowError("この IR には，S0 で追加する項目がすでにあります。S0 の前の IR を入力にしてください。")
    card = normalize_objective_card(card_dict)
    flags = V2Flags()
    system, user = build_goal_prompt(card, flags, ir_record)
    v1: Optional[Dict[str, Any]] = None
    for _ in range(max_retries + 1):
        try:
            out = run_ir_call(client, config, system, user, ir_record,
                              [("objective_card", "objective_elements")], PROCESS_GOALS, copy_check)
        except IRCopyError as exc:
            raise FlowError(f"S0（目標の要素の取り出し）に失敗しました: {exc}") from exc
        if _parse_elements(out["objective_card"].get("objective_elements"), True):
            v1 = out
            break
    if v1 is None:
        raise FlowError(f"S0: {max_retries + 1} 回試しても，目標の要素を取り出せませんでした。")
    call1 = copy_check["calls"][-1]
    started = now()
    sentences = split_sentences(v1["objective_card"].get("contradiction", ""))
    v1 = with_contradiction_sentences(v1, sentences)
    append_divergence_log(v1, [
        divergence_log_entry(PROCESS_GOALS, "llm", [OBJECTIVE_ELEMENTS_PATH], call1),
        divergence_log_entry(PROCESS_SENTENCES, "code", [SENTENCES_PATH],
                             started_at=started, finished_at=now()),
    ])
    return v1


def run_s1(ir: Dict[str, Any], client, config: AppConfig, n_judgments: int = 3) -> Dict[str, Any]:
    """S1: 直接解いて点検する。config は全体の設定（工程別の設定はここで取り出す）。"""
    items = inspection_items(ir)
    item_ids = [it["id"] for it in items]
    solve_cfg = config.for_solve()
    inspect_cfg = config.for_inspect()
    solved = solve_directly(client, solve_cfg, ir, item_ids)
    inspections: List[Dict[str, Any]] = []
    for cand in solved["candidates"]:
        text = solution_text(cand)
        res = inspect_solution(client, inspect_cfg, items, text, n_judgments, cand["candidate_id"])
        res["solution_text"] = text
        inspections.append(res)
    best = best_candidate(inspections)
    return {"items": items, "solve": solved, "inspections": inspections,
            "best_candidate_id": best["candidate_id"] if best else None,
            "best_marks": best["marks"] if best else {},
            "best_confidence": best["confidence"] if best else 0.0,
            "route": best["route"] if best else None}


def run_s0_s1(ir_record: Dict[str, Any], client, config: AppConfig, out_dir: str,
              n_judgments: int = 3) -> Dict[str, Any]:
    """S0 と S1 を順に行い，結果を out_dir に保存する。途中で止まっても，そこまでの記録は残す。"""
    os.makedirs(out_dir, exist_ok=True)
    dcfg = config.for_decomposition()
    copy_check = new_copy_check(dcfg)
    try:
        ir = run_s0(ir_record, client, dcfg, copy_check)
    finally:
        _write_json(os.path.join(out_dir, "ir_copy_check.json"), copy_check)
    _write_json(os.path.join(out_dir, "ir_s0.json"), ir)

    result = run_s1(ir, client, config, n_judgments)
    solve = result["solve"]
    append_divergence_log(ir, [
        _summary_entry(PROCESS_SOLVE, solve["model"], solve["started_at"], solve["finished_at"],
                       {"candidate_ids": [c["candidate_id"] for c in solve["candidates"]],
                        "saved_to": "direct_solve.json"}),
        _summary_entry(PROCESS_INSPECT, result["inspections"][0]["model"],
                       result["inspections"][0]["started_at"], result["inspections"][-1]["finished_at"],
                       {"n_judgments": n_judgments, "best_candidate_id": result["best_candidate_id"],
                        "best_marks": result["best_marks"], "route": result["route"],
                        "saved_to": "direct_solve.json"}),
    ])
    _write_json(os.path.join(out_dir, "ir_s0.json"), ir)
    _write_json(os.path.join(out_dir, "direct_solve.json"), result)
    with open(os.path.join(out_dir, "direct_solve.md"), "w", encoding="utf-8") as f:
        f.write(render_markdown(result))
    return result


def _summary_entry(process: str, model: str, started: str, finished: str,
                   summary: Dict[str, Any]) -> Dict[str, Any]:
    """divergence_log の 1 件（IR に項目を追加しない処理。結果の要約と保存先だけを書く）。"""
    entry = divergence_log_entry(process, "llm", [], started_at=started, finished_at=finished)
    entry["model"] = {"requested": model}
    entry["summary"] = summary
    return entry


def _write_json(path: str, data: Any) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


ROUTE_LABELS = {"done": "完了（すべて ○）", "search": "検索へ（S2。△ だけ）",
                "split": "分割できるかの判定へ（S3。× がある）"}


def render_markdown(result: Dict[str, Any]) -> str:
    """direct_solve.json の要約（人が読む用）。"""
    items = result["items"]
    lines = ["# 直接解く段階（S1）の結果", ""]
    lines.append(f"- 最もよい候補: {result['best_candidate_id']}")
    lines.append(f"- 次の段階: {ROUTE_LABELS.get(result['route'], result['route'])}")
    lines.append(f"- 確信度（○ の項目の割合）: {result['best_confidence']}")
    lines += ["", "## 点検の項目", "", "| 項目 | 種類 | 内容 | 達成条件 |", "|---|---|---|---|"]
    for it in items:
        lines.append(f"| {it['id']} | {it['kind']} | {it['content']} | {' / '.join(it['conditions'])} |")
    lines += ["", "## 候補ごとの印（3 回の判定 → まとめた印）", ""]
    header = "| 候補 | " + " | ".join(it["id"] for it in items) + f" | {MARK_OK} | {MARK_UNSURE} | {MARK_NG} | 行き先 |"
    lines += [header, "|" + "---|" * (len(items) + 5)]
    for ins in result["inspections"]:
        cells = []
        for row in ins["items"]:
            cells.append(f"{''.join(row['judgment_marks'])} → {row['mark']}")
        c = ins["counts"]
        lines.append(f"| {ins['candidate_id']} | " + " | ".join(cells)
                     + f" | {c[MARK_OK]} | {c[MARK_UNSURE]} | {c[MARK_NG]} | {ins['route']} |")
    for cand, ins in zip(result["solve"]["candidates"], result["inspections"]):
        lines += ["", f"## 候補 {cand['candidate_id']}", "", f"方向性: {cand['direction']}", ""]
        for m in cand["measures"]:
            lines.append(f"- {m['item_id']}: {m['measure'] or '（書かれていない）'}")
        lines += ["", "| 項目 | 回 | q1 | q2 | 引用あり | 印 | 理由 |", "|---|---|---|---|---|---|---|"]
        for row in ins["items"]:
            for k, j in enumerate(row["judgments"], start=1):
                reason = j["reason"].replace("|", "｜").replace("\n", " ")
                lines.append(f"| {row['item_id']} | {k} | {j['q1']} | {j['q2']} | "
                             f"{'○' if j['evidence_found'] else '×'} | {j['mark']} | {reason} |")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- #
# 改訂案の流れ（2026-12-07。docs/research_context.md の「流れの改訂案」）
# --------------------------------------------------------------------------- #
# S1: 元の IR（加工しない）を直接解き，objective・contradiction の文と X1 で点検する。
# S2: △ だけなら，△ の文ごとに検索して解き直し，S1 と S2 の候補を合わせて最もよい候補を選ぶ。
# S3: × が残れば，ここで初めて目標の要素を取り出し（問題分割の呼び出し 1），数える。
#     1 件 → 未解決ありで出力（unresolved），2 件以上 → 問題分割へ（decompose）。
#     数える前に要件①（条件・様子だけの目標の要素がないか）を J1 で判定する（2026-12-21）。
# S4: 分割（呼び出し 2 から。decompose_from_goal_ir）→ フィルター（6要件）→ 作り直し・追加
#     （run_s4_filter。2026-12-21）。部分問題版 IR の生成（subproblem_ir_builder.py）は作った。部分問題ごとの S1・S2・統合はまだない。
# 案 B（2026-12-13 の打ち合わせで既定に決まった）: S1 で完了した（すべて ○）ときも，X1 を除く
#     すべての項目を 1 回ずつ検索して解き直す（S2 と同じ処理。12-07 の案 A・案 B の比較と同じ範囲）。
#     S1 と S2 の候補を合わせて最もよい候補を選ぶ（S1 の候補はすべて ○ なので，行き先は完了のまま）。
#     文献とアイデアの種は s2.json に残り，企画案の生成に渡す。search_when_done=False なら案 A
#     （S1 で完了したら検索しない。2026-12-07 の 5 回の実行と同じ）。
# 元の IR ファイルは書き換えない。S3 で目標の要素を加えた IR は ir_s3.json に保存する。

ROUTE_UNRESOLVED = "unresolved"   # 目標の要素が 1 件。分割せずに未解決ありで出力する
ROUTE_DECOMPOSE = "decompose"     # 目標の要素が 2 件以上。S4（問題分割）へ

RAW_ROUTE_LABELS = {"done": "完了", "search": "検索（S2）へ", "split": "分割できるかの判定（S3）へ",
                    ROUTE_UNRESOLVED: "未解決ありで出力（目標の要素が 1 件）",
                    ROUTE_DECOMPOSE: "問題分割（S4）へ（目標の要素が 2 件以上）"}


def run_s1_raw(ir_record: Dict[str, Any], client, config: AppConfig,
               n_judgments: int = 3, criteria_version: str = "v3") -> Dict[str, Any]:
    """改訂案の S1。config は全体の設定。"""
    from direct_solver import solve_raw
    from solution_inspector import sentence_items
    items = sentence_items(ir_record)
    solved = solve_raw(client, config.for_solve(), ir_record)
    inspect_cfg = config.for_inspect()
    inspections: List[Dict[str, Any]] = []
    for cand in solved["candidates"]:
        text = solution_text(cand)
        res = inspect_solution(client, inspect_cfg, items, text, n_judgments, cand["candidate_id"],
                               criteria_version)
        res["solution_text"] = text
        inspections.append(res)
    best = best_candidate(inspections)
    return {"mode": "raw", "criteria_version": criteria_version, "items": items, "solve": solved,
            "inspections": inspections,
            "best_candidate_id": best["candidate_id"] if best else None,
            "best_marks": best["marks"] if best else {},
            "best_confidence": best["confidence"] if best else 0.0,
            "route": best["route"] if best else None}


def run_s3(ir_record: Dict[str, Any], client, config: AppConfig, out_dir: str,
           judge_goals: bool = True, n_judgments: int = 3, reject_min: int = 3,
           max_redo: int = S3_MAX_REDO) -> Dict[str, Any]:
    """改訂案の S3。目標の要素を取り出して数える（取り出しは S0 の処理をそのまま使う）。

    judge_goals なら，数える前に要件①（条件・様子だけの目標の要素がないか）を J1 で判定する
    （2026-12-21）。条件・様子だけの要素があれば取り出しからやり直し（上限 max_redo 回），
    それでも残れば分割せずに未解決ありで出力する。judge_goals=False なら 2026-12-07 の形。
    """
    from decomposition_filter import judge_goal_elements
    dcfg = config.for_decomposition()
    copy_check = new_copy_check(dcfg)
    checks: List[Dict[str, Any]] = []
    try:
        for attempt in range(1, max_redo + 2):
            ir = run_s0(ir_record, client, dcfg, copy_check)
            if not judge_goals:
                break
            chk = judge_goal_elements(ir, client, config, n_judgments, reject_min)
            chk["attempt"] = attempt
            checks.append(chk)
            if not chk["condition_only_ids"]:
                break
    finally:
        _write_json(os.path.join(out_dir, "ir_copy_check.json"), copy_check)
    out: Dict[str, Any] = {}
    if judge_goals:
        last = checks[-1]
        entry = _summary_entry(PROCESS_GOAL_CHECK, last["model"], checks[0]["started_at"],
                               last["finished_at"],
                               {"attempts": len(checks), "condition_only_ids": last["condition_only_ids"],
                                "n_judgments": n_judgments, "reject_min": reject_min,
                                "saved_to": "goal_check.json"})
        append_divergence_log(ir, [entry])
        _write_json(os.path.join(out_dir, "goal_check.json"), {"attempts": checks})
        out["goal_check"] = {"attempts": len(checks), "condition_only_ids": last["condition_only_ids"]}
    _write_json(os.path.join(out_dir, "ir_s3.json"), ir)
    elements = ir["objective_card"].get("objective_elements") or []
    ids = [str(e.get("id", "")) for e in elements if isinstance(e, dict)]
    if judge_goals and checks[-1]["condition_only_ids"]:
        route = ROUTE_UNRESOLVED
        out["unresolved_reason"] = "条件・様子だけの目標の要素が残った（要件①）"
    else:
        route = ROUTE_DECOMPOSE if len(ids) >= 2 else ROUTE_UNRESOLVED
    return dict(goal_element_ids=ids, n_goal_elements=len(ids), route=route, saved_to="ir_s3.json", **out)


def run_s4_filter(ir_s3: Dict[str, Any], client, config: AppConfig, out_dir: str,
                  num_patterns: int = 3, n_judgments: int = 3, reject_min: int = 3,
                  max_redo: int = S4_MAX_REDO) -> Dict[str, Any]:
    """S4 の最初の段階: 分割（呼び出し 2 から）→ フィルター → 作り直し・追加（2026-12-21）。

    ir_s3 は S3 で目標の要素を加えた IR。使える分割軸が 1 つもなければ分割からやり直し
    （上限 max_redo 回），それでもなければ未解決ありで出力する（route=unresolved）。
    保存するもの: ir_s4.json（フィルターの後の IR。最後の試行），ir_s4_try<k>_decomposed.json
    （各試行のフィルター前の IR），s4_filter.json（全試行の判定・作り直しの記録），
    s4_filter.md，ir_copy_check_s4.json（分割の呼び出しの照合の記録）。
    """
    from problem_decomposer_v2 import decompose_from_goal_ir
    from subproblem_rebuilder import filter_decomposition
    os.makedirs(out_dir, exist_ok=True)
    copy_check = new_copy_check(config.for_decomposition())
    tries: List[Dict[str, Any]] = []
    record: Dict[str, Any] = {"started_at": now(), "tries": tries}
    try:
        for k in range(1, max_redo + 2):
            result = decompose_from_goal_ir(ir_s3, client, config, num_patterns, copy_check=copy_check)
            ir = result.ir_record
            _write_json(os.path.join(out_dir, f"ir_s4_try{k}_decomposed.json"), ir)
            card = normalize_objective_card(ir["objective_card"])
            rec = filter_decomposition(result, ir, card, client, config, num_patterns,
                                       n_judgments, reject_min)
            rec["try"] = k
            tries.append(rec)
            _write_json(os.path.join(out_dir, "ir_s4.json"), ir)
            if rec["summary"]["usable_pattern_ids"]:
                break
        usable = tries[-1]["summary"]["usable_pattern_ids"]
        record.update(usable_pattern_ids=usable, n_tries=len(tries),
                      route="filtered" if usable else ROUTE_UNRESOLVED, finished_at=now())
    except Exception as exc:  # noqa: BLE001  途中で止まったことを記録してから投げ直す
        record.update(error=repr(exc), finished_at=now())
        raise
    finally:
        _write_json(os.path.join(out_dir, "ir_copy_check_s4.json"), copy_check)
        _write_json(os.path.join(out_dir, "s4_filter.json"), record)
    with open(os.path.join(out_dir, "s4_filter.md"), "w", encoding="utf-8") as f:
        f.write(render_s4_markdown(record))
    return {"route": record["route"], "usable_pattern_ids": record["usable_pattern_ids"],
            "n_tries": record["n_tries"], "saved_to": "ir_s4.json"}


def render_s4_markdown(record: Dict[str, Any]) -> str:
    """s4_filter.json の要約（人が読む用）。"""
    lines = ["# S4 の分割とフィルターの結果", "",
             f"- 分割の試行: {record.get('n_tries')} 回",
             f"- 使える分割軸: {', '.join(record.get('usable_pattern_ids') or []) or 'なし'}",
             f"- 行き先: {record.get('route')}", ""]
    for t in record["tries"]:
        sm = t["summary"]
        lines += [f"## 試行 {t['try']}", "",
                  f"- 作り直し {sm['rebuilds']} 回，追加 {sm['adds']} 回，除いた部分問題 "
                  f"{len(sm['removed_subproblems'])} 件", ""]
        for p in t["patterns"]:
            state = "使える" if p["usable"] else "使えない（" + "，".join(
                f"{r['requirement']} {r['kind']} {r['detail']}" for r in p["unusable_reasons"]) + "）"
            lines += [f"### {p['pattern_id']}: {state}", "",
                      f"- 最後の部分問題: {', '.join(p['final_subproblem_ids'])}", "",
                      "| 回 | 出来事 | 部分問題 | 結果 |", "|---|---|---|---|"]
            for ev in p["events"]:
                if ev["event"] == "check":
                    if ev["passed"]:
                        res = "通る"
                    else:
                        res = "弾く: " + "；".join(f"{r['requirement']} {r['text']}" for r in ev["reasons"])
                    labels = " ".join(f"{j['judge']}={'/'.join(str(x) for x in j['labels'])}"
                                      for j in ev["llm_judgments"])
                    if labels:
                        res += f"（{labels}）"
                    lines.append(f"| {ev['round']} | 確認 | {ev['subproblem_id']} | {res} |")
                elif ev["event"] == "rebuild":
                    name = (ev["after"] or {}).get("name", "（読めず）")
                    lines.append(f"| {ev['round']} | 作り直し {ev['attempt']} 回目 | {ev['subproblem_id']} | {name} |")
                elif ev["event"] == "add":
                    name = (ev["after"] or {}).get("name", "（読めず）")
                    lines.append(f"| {ev['round']} | 追加 | {ev['gaps']} | {name} |")
                elif ev["event"] == "remove":
                    lines.append(f"| {ev['round']} | 除く | {ev['subproblem_id']} | |")
            lines.append("")
    return "\n".join(lines) + "\n"


def run_raw_flow(ir_record: Dict[str, Any], client, config: AppConfig, out_dir: str,
                 cache_dir: str, n_judgments: int = 3, criteria_version: str = "v3",
                 stop_after_s1: bool = False, search_when_done: bool = True,
                 judge_goals: bool = True, run_s4: bool = False) -> Dict[str, Any]:
    """改訂案の S1 → S2 → S3 を，行き先に従って順に行い，結果を out_dir に保存する。

    stop_after_s1 なら S1 だけで止める（行き先は記録する）。途中で止まっても，そこまでの記録は残す。
    search_when_done なら，S1 で完了したときも X1 を除くすべての項目を 1 回ずつ検索して解き直す（案 B）。
    judge_goals なら，S3 で要件①（J1）を判定する。run_s4 なら，S3 で分割へ進んだとき S4 の分割と
    フィルターと部分問題版 IR の生成まで行う（S4 の残りの段階はまだないので，既定では行わない）。
    """
    from search_resolve import run_s2_raw
    os.makedirs(out_dir, exist_ok=True)
    flow: Dict[str, Any] = {"mode": "raw", "criteria_version": criteria_version,
                            "search_when_done": search_when_done, "started_at": now(), "steps": []}
    try:
        s1 = run_s1_raw(ir_record, client, config, n_judgments, criteria_version)
        _write_json(os.path.join(out_dir, "s1.json"), s1)
        flow["steps"].append({"step": "S1", "best_candidate_id": s1["best_candidate_id"],
                              "best_marks": s1["best_marks"], "confidence": s1["best_confidence"],
                              "route": s1["route"]})
        route = s1["route"]
        final = {"from": "S1", "candidate_id": s1["best_candidate_id"], "marks": s1["best_marks"],
                 "confidence": s1["best_confidence"],
                 "solution_text": next((i["solution_text"] for i in s1["inspections"]
                                        if i["candidate_id"] == s1["best_candidate_id"]), "")}
        if not stop_after_s1 and route == "done" and search_when_done:
            # 案 B: 完了しても 1 回は検索する。X1 は検索で補う項目ではないので除く
            targets = [it["id"] for it in s1["items"] if it["kind"] != KIND_FEASIBILITY]
            s2 = run_s2_raw(ir_record, s1["items"], targets, s1["inspections"], client, config,
                            cache_dir, n_judgments, criteria_version)
            _write_json(os.path.join(out_dir, "s2.json"), s2)
            if s2["resolved"]:
                pool = s2["inspections"] + s1["inspections"]
                best = next(r for r in pool if r["candidate_id"] == s2["best_candidate_id"])
                final = {"from": s2["best_from"], "candidate_id": best["candidate_id"],
                         "marks": best["marks"], "confidence": best["confidence"],
                         "solution_text": best["solution_text"]}
            flow["steps"].append({"step": "S2", "trigger": "done", "targets": targets,
                                  "n_sources": s2["n_sources"], "resolved": s2["resolved"],
                                  "best_candidate_id": s2.get("best_candidate_id"),
                                  "best_from": s2.get("best_from"), "best_marks": s2.get("best_marks"),
                                  "route": route})
        elif not stop_after_s1 and route == "search":
            targets = [k for k, m in s1["best_marks"].items() if m == MARK_UNSURE]
            s2 = run_s2_raw(ir_record, s1["items"], targets, s1["inspections"], client, config,
                            cache_dir, n_judgments, criteria_version)
            _write_json(os.path.join(out_dir, "s2.json"), s2)
            if s2["resolved"]:
                # 解き直しても △ か × が残れば S3 へ（S2 は 1 回だけ）
                route = "done" if s2["route"] == "done" else "split"
                pool = s2["inspections"] + s1["inspections"]
                best = next(r for r in pool if r["candidate_id"] == s2["best_candidate_id"])
                final = {"from": s2["best_from"], "candidate_id": best["candidate_id"],
                         "marks": best["marks"], "confidence": best["confidence"],
                         "solution_text": best["solution_text"]}
            else:
                route = "split"
            flow["steps"].append({"step": "S2", "trigger": "search", "targets": targets,
                                  "n_sources": s2["n_sources"],
                                  "resolved": s2["resolved"],
                                  "best_candidate_id": s2.get("best_candidate_id"),
                                  "best_from": s2.get("best_from"), "best_marks": s2.get("best_marks"),
                                  "route": route})
        if not stop_after_s1 and route == "split":
            s3 = run_s3(ir_record, client, config, out_dir, judge_goals, n_judgments)
            route = s3["route"]
            flow["steps"].append(dict(step="S3", **s3))
            if run_s4 and route == ROUTE_DECOMPOSE:
                with open(os.path.join(out_dir, "ir_s3.json"), encoding="utf-8") as f:
                    ir_s3 = json.load(f)
                s4 = run_s4_filter(ir_s3, client, config, out_dir, n_judgments=n_judgments)
                route = s4["route"]
                flow["steps"].append(dict(step="S4", **s4))
                if route == "filtered":
                    # 部分問題版 IR の生成（コード。2026-12-21）
                    from subproblem_ir_builder import write_all
                    with open(os.path.join(out_dir, "ir_s4.json"), encoding="utf-8") as f:
                        ir_s4 = json.load(f)
                    index = write_all(ir_s4, out_dir)
                    flow["steps"].append({"step": "S4-subproblem_ir", "count": index["count"],
                                          "saved_to": "subproblem_ir/index.json"})
        flow.update(route=route, final=final, finished_at=now())
    except Exception as exc:  # noqa: BLE001  途中で止まったことを記録してから投げ直す
        flow.update(error=repr(exc), finished_at=now())
        raise
    finally:
        _write_json(os.path.join(out_dir, "flow.json"), flow)
    with open(os.path.join(out_dir, "flow.md"), "w", encoding="utf-8") as f:
        f.write(render_raw_markdown(flow, s1))
    return flow


def render_raw_markdown(flow: Dict[str, Any], s1: Dict[str, Any]) -> str:
    """改訂案の流れの要約（人が読む用）。"""
    lines = ["# 改訂案の流れ（元の IR を直接解く）の結果", "",
             f"- 最後の行き先: {RAW_ROUTE_LABELS.get(flow.get('route'), flow.get('route'))}",
             f"- 最もよい候補: {flow['final']['candidate_id']}（{flow['final']['from']}）",
             f"- 点検の印: {' '.join(k + v for k, v in flow['final']['marks'].items())}",
             f"- 確信度: {flow['final']['confidence']}", "", "## 段階", ""]
    for st in flow["steps"]:
        lines.append(f"- {st['step']}: " + ", ".join(f"{k}={v}" for k, v in st.items() if k != "step"))
    lines += ["", "## 点検の項目", "", "| 項目 | 種類 | 内容 |", "|---|---|---|"]
    for it in s1["items"]:
        lines.append(f"| {it['id']} | {it['kind']} | {it['content']} |")
    lines += ["", "## S1 の候補", ""]
    for cand, ins in zip(s1["solve"]["candidates"], s1["inspections"]):
        marks = " ".join(f"{r['item_id']}{''.join(r['judgment_marks'])}→{r['mark']}" for r in ins["items"])
        lines += [f"### {cand['candidate_id']}（{marks}）", "", ins["solution_text"], ""]
        for row in ins["items"]:
            for k, j in enumerate(row["judgments"], start=1):
                reason = j["reason"].replace("\n", " ")
                lines.append(f"- {row['item_id']} {k} 回目: {j['mark']}（{reason}）")
        lines.append("")
    lines += ["## 最もよい候補の文", "", flow["final"]["solution_text"], ""]
    return "\n".join(lines) + "\n"
