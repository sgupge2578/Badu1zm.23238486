"""
direct_solve_flow.py
====================
試行中の流れ（直接解く → 検索 → 分割）のうち，S0 と S1 をつなぐ（2026-12-06〜）。
docs/research_context.md の「試行中の方針」。S2（検索）・S3・S4（分割）はまだない。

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
    MARK_NG,
    MARK_OK,
    MARK_UNSURE,
    best_candidate,
    inspect_solution,
    inspection_items,
)

PROCESS_SOLVE = "direct_solve/solve"
PROCESS_INSPECT = "direct_solve/inspect"
S0_MAX_RETRIES = 2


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
