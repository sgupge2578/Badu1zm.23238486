"""
subproblem_rebuilder.py
=======================
問題分割のフィルターで弾いた部分問題の作り直しと，足りない部分問題の追加（2026-12-21〜）。
あわせて，フィルター全体の流れ（filter_decomposition）もここに置く。
docs/research_context.md の「8要件の位置づけの変更」「開発の前に決めたこと」。

呼び出しの形（2026-11-23 決定）:
    入力は，除外の理由（または足りないもの）をコードが divergence_log に追加した IR（IR の全体）。
    出力は，作り直した（追加する）部分問題 1 つの JSON だけ。コードが IR の該当の場所に差し込み，
    差し替え・追加を divergence_log に記録する（IR 全体を出力させる IRW の形はとらない。
    小さな修正を繰り返すので，写し間違いの危険が増えるだけのため）。
    部分問題の項目・守ること・スキーマは，問題分割（呼び出し 2）のプロンプトのものをそのまま使う
    （分割の指示と食い違わないよう，build_decomposition_prompt の出力から切り出す）。
    モデルは問題分割と同じ（DECOMPOSITION_MODEL）。

流れ（分割軸ごと。filter_decomposition）:
    1. 通常の部分問題を 1 つずつ確かめる（decomposition_filter.check_subproblem）。
    2. 弾いた部分問題は作り直し（上限 max_rebuild 回），作り直したものをもう一度確かめる。
       上限でもだめなら，その部分問題を除く。
    3. 割り当てのない目標の要素か，引用されていない contradiction の文があれば，
       それを扱う部分問題を 1 つ加える（上限 max_add 回）。加えたものも 1・2 で確かめる。
    4. 最後に，② と ⑥ を満たし，通常の部分問題が 2〜6 件の分割軸だけを使える分割軸とする。
弾いた部分問題・理由・作り直しの回数は，すべて記録に残す。
"""

from __future__ import annotations

import copy
import json
import re
from dataclasses import replace
from typing import Any, Dict, List, Optional, Tuple

from config import AppConfig
from decomposition_filter import (
    MAX_SUBPROBLEMS,
    MIN_SUBPROBLEMS,
    N_JUDGMENTS,
    REJECT_MIN,
    check_subproblem,
    count_ok,
    is_regular,
    pattern_gaps,
    summarize_reasons,
)
from ir_passthrough import append_divergence_log, chat_json_recorded, divergence_log_entry, now
from models import ObjectiveCard
from problem_decomposer_v2 import (
    SYSTEM_V1,
    V2Flags,
    _parse_elements,
    _parse_subproblem_v2,
    apply_contradiction_quotes,
    build_decomposition_prompt,
    derive_linked_ir_items,
    inherit_ir_fields,
    problem_decomposition_for_ir,
    validate_decomposition_v2,
)

PROCESS_FILTER = "problem_decomposition/filter"
PROCESS_REBUILD = "problem_decomposition/rebuild"
PROCESS_ADD = "problem_decomposition/add_subproblem"
PROCESS_REMOVE = "problem_decomposition/remove_subproblem"
PROCESS_FILTER_RESULT = "problem_decomposition/filter_result"
MAX_REBUILD = 2
MAX_ADD = 2


class RebuildError(Exception):
    """作り直し・追加の呼び出しの失敗（JSON の再試行切れなど。処理の失敗として止める）。"""


# --------------------------------------------------------------------------- #
# プロンプト
# --------------------------------------------------------------------------- #
def _section(text: str, start: str, end: str) -> str:
    i = text.index(start)
    j = text.index(end, i)
    return text[i:j].rstrip("\n")


def subproblem_spec(ir: Dict[str, Any], card: ObjectiveCard) -> Tuple[str, str]:
    """問題分割のプロンプトから，(部分問題の項目と守ること, 部分問題 1 つのスキーマ) を切り出す。

    通常の部分問題 1 つだけを作るので，統合課題・パターン・ID の連番に関する行は除く。
    """
    flags = replace(V2Flags(), c7=False)
    goals = _parse_elements(ir["objective_card"].get("objective_elements"), flags.c1b)
    _, user = build_decomposition_prompt(card, 3, flags, goals, ir_record=ir)
    spec = _section(user, "# 部分問題の項目", "# 出力の作り方")
    drop = ("- subproblem_type:", "- related_subproblem_ids:", "- pattern_id は DP-001 から")
    spec = "\n".join(line for line in spec.split("\n") if not line.startswith(drop))
    spec = spec.replace("（手順1の ID）", "（入力IRの objective_card.objective_elements の ID）")
    spec = spec.replace("，viewpoint_evidence）", "）")
    spec = spec.replace("ir_evidence と viewpoint_evidence の ir_item", "ir_evidence の ir_item")

    schema_lines = _section(user, "# 出力JSONスキーマ", "# 出力\n").split("\n")
    i = next(k for k, l in enumerate(schema_lines) if '"subproblem_id": "SP-001"' in l)
    j = next(k for k, l in enumerate(schema_lines) if '"decomposition_axis"' in l)
    body = [l.strip() for l in schema_lines[i:j + 1]
            if not any(x in l for x in ('"subproblem_id"', '"subproblem_type"', '"related_subproblem_ids"'))]
    schema = "\n".join(["# 出力JSONスキーマ", "{", '  "subproblem": {']
                       + ["    " + l for l in body] + ["  }", "}"])
    return spec, schema


def build_rebuild_prompt(ir: Dict[str, Any], card: ObjectiveCard, pattern_id: str,
                         subproblem_id: str) -> Tuple[str, str]:
    spec, schema = subproblem_spec(ir, card)
    request = "\n".join([
        "# 依頼",
        f"入力IRの problem_decomposition にある分割パターン {pattern_id} の部分問題 {subproblem_id} は，"
        "問題分割のフィルターで除外されました。",
        f"除外の理由は，入力IRの divergence_log の最後の記録（process が {PROCESS_FILTER} のもの）にあります。",
        "この部分問題の代わりになる通常の部分問題を1つ作ってください。",
        "- 除外の理由を解消してください。",
        f"- 分割パターン {pattern_id} の観点（viewpoint）に沿い，同じパターンのほかの部分問題との分担を保ってください。",
        "- 除外された部分問題に割り当てられていた目標の要素（入力IRの objective_card.objective_elements にある ID）と，"
        "引用していた contradiction の文は，作り直す部分問題でも受け持ってください。",
    ])
    return SYSTEM_V1, _join(ir, request, spec, schema)


def build_add_prompt(ir: Dict[str, Any], card: ObjectiveCard, pattern_id: str) -> Tuple[str, str]:
    spec, schema = subproblem_spec(ir, card)
    request = "\n".join([
        "# 依頼",
        f"入力IRの problem_decomposition にある分割パターン {pattern_id} には，どの通常の部分問題にも"
        "割り当てられていない目標の要素か，どの通常の部分問題も引用していない contradiction の文があります。",
        f"それらは，入力IRの divergence_log の最後の記録（process が {PROCESS_FILTER} のもの）にあります。",
        f"それらをすべて扱う通常の部分問題を1つ作ってください。分割パターン {pattern_id} に加えます。",
        "- 割り当てられていない目標の要素の ID はすべて goal_elements に，"
        "引用されていない文はすべて contradiction の quotes に入れてください。",
        f"- 分割パターン {pattern_id} の観点（viewpoint）に沿ってください。",
    ])
    return SYSTEM_V1, _join(ir, request, spec, schema)


def _join(ir: Dict[str, Any], request: str, spec: str, schema: str) -> str:
    head = "# 入力IR\n" + json.dumps(ir, ensure_ascii=False, indent=2)
    return "\n\n".join([head, request, spec, schema,
                        "# 出力\n上記スキーマに従うJSONオブジェクトのみを出力してください。"]) + "\n"


# --------------------------------------------------------------------------- #
# 呼び出し
# --------------------------------------------------------------------------- #
def call_subproblem(client, dcfg: AppConfig, system: str, user: str, process: str,
                    p_index: int, s_index: int) -> Tuple[Optional[Any], Dict[str, Any]]:
    """部分問題 1 つを出力させる。(部分問題（読めなければ None）, 呼び出しの記録) を返す。"""
    started = now()
    data, tries = chat_json_recorded(client, dcfg, system, user)
    record = {"process": process, "model": dcfg.model, "json_tries": tries,
              "started_at": started, "finished_at": now()}
    if data is None:
        raise RebuildError(f"{process}: 出力を JSON として読めませんでした（{len(tries)} 回）: "
                           f"{tries[-1].get('error', '') if tries else ''}")
    raw = data.get("subproblem") if isinstance(data, dict) else None
    if not isinstance(raw, dict) and isinstance(data, dict) and "name" in data:
        raw = data
    sp = _parse_subproblem_v2(raw, p_index, s_index, V2Flags()) if isinstance(raw, dict) else None
    record["parsed"] = sp is not None
    if sp is not None:
        sp.subproblem_type = "regular"
        sp.related_subproblem_ids = []
    return sp, record


def _next_subproblem_id(result) -> str:
    nums = [int(m.group(1)) for p in result.patterns for sp in p.subproblems
            for m in [re.match(r"SP-(\d+)$", sp.subproblem_id)] if m]
    return f"SP-{(max(nums) if nums else 0) + 1:03d}"


def _refresh(result, card: ObjectiveCard, ir: Dict[str, Any], num_patterns: int,
             sentences: List[str]) -> None:
    """部分問題を差し替え・追加・除去した後の後処理（ID は振り直さない）。IR の problem_decomposition も更新する。"""
    flags = V2Flags(**{k: bool(v) for k, v in result.flags.items()}) if result.flags else V2Flags()
    inherit_ir_fields(result, card)
    apply_contradiction_quotes(result)
    derive_linked_ir_items(result, card)
    validation = validate_decomposition_v2(result, card, num_patterns, flags, sentences)
    validation["ids"] = (result.validation or {}).get("ids")
    result.validation = validation
    filt = ir.get("problem_decomposition", {}).get("filter")
    ir["problem_decomposition"] = problem_decomposition_for_ir(result)
    if filt is not None:
        ir["problem_decomposition"]["filter"] = filt


def _path(p_index: int, s_index: Optional[int] = None) -> str:
    base = f"problem_decomposition.patterns[{p_index}]"
    return base if s_index is None else f"{base}.subproblems[{s_index}]"


# --------------------------------------------------------------------------- #
# フィルター全体の流れ
# --------------------------------------------------------------------------- #
def filter_decomposition(result, ir: Dict[str, Any], card: ObjectiveCard, client, config: AppConfig,
                         num_patterns: int = 3, n_judgments: int = N_JUDGMENTS,
                         reject_min: int = REJECT_MIN, max_rebuild: int = MAX_REBUILD,
                         max_add: int = MAX_ADD) -> Dict[str, Any]:
    """分割の結果（result）と IR（v2。ir）をフィルターにかけ，作り直し・追加・除去をする。

    result と ir はその場で書き換える（ir の problem_decomposition と divergence_log）。
    config は全体の設定。戻り値は記録（s4_filter.json に保存するもの）。
    """
    fcfg = config.for_filter()
    dcfg = config.for_decomposition()
    goal_ids = [str(e.get("id")) for e in ir["objective_card"].get("objective_elements") or []
                if isinstance(e, dict)]
    sentences = [str(s) for s in ir["objective_card"].get("contradiction_sentences") or []]
    started = now()
    patterns_log: List[Dict[str, Any]] = []
    for p_index, pattern in enumerate(result.patterns):
        patterns_log.append(_filter_pattern(result, pattern, p_index, ir, card, client, fcfg, dcfg,
                                            goal_ids, sentences, num_patterns, n_judgments,
                                            reject_min, max_rebuild, max_add))
    usable = [p["pattern_id"] for p in patterns_log if p["usable"]]
    summary = {
        "usable_pattern_ids": usable,
        "unusable": [{"pattern_id": p["pattern_id"], "reasons": p["unusable_reasons"]}
                     for p in patterns_log if not p["usable"]],
        "removed_subproblems": [{"pattern_id": p["pattern_id"], "subproblem_id": r["subproblem_id"]}
                                for p in patterns_log for r in p["removed"]],
        "rebuilds": sum(p["n_rebuild_calls"] for p in patterns_log),
        "adds": sum(p["n_add_calls"] for p in patterns_log),
        "n_judgments": n_judgments, "reject_min": reject_min,
        "max_rebuild": max_rebuild, "max_add": max_add,
        "subproblem_count": {"min": MIN_SUBPROBLEMS, "max": MAX_SUBPROBLEMS},
        "note": "フィルター（6要件）の結果。明らかに論外なものだけを弾く。詳細は s4_filter.json。",
    }
    ir["problem_decomposition"]["filter"] = summary
    entry = divergence_log_entry(PROCESS_FILTER_RESULT, "code", ["problem_decomposition.filter"],
                                 started_at=started, finished_at=now())
    append_divergence_log(ir, [entry])
    return {"filter_model": fcfg.model, "rebuild_model": dcfg.model, "summary": summary,
            "patterns": patterns_log, "started_at": started, "finished_at": now()}


def _filter_pattern(result, pattern, p_index: int, ir: Dict[str, Any], card: ObjectiveCard, client,
                    fcfg: AppConfig, dcfg: AppConfig, goal_ids: List[str], sentences: List[str],
                    num_patterns: int, n: int, reject_min: int, max_rebuild: int,
                    max_add: int) -> Dict[str, Any]:
    state: Dict[str, Dict[str, Any]] = {}
    events: List[Dict[str, Any]] = []
    removed: List[Dict[str, Any]] = []
    n_rebuild = n_add = 0
    round_no = 0
    while True:
        round_no += 1
        changed = False
        for sp in [s for s in pattern.subproblems if is_regular(s)]:
            st = state.setdefault(sp.subproblem_id, {"rebuilds": 0, "passed": False})
            if st["passed"]:
                continue
            chk = check_subproblem(sp, card, sentences, goal_ids, client, fcfg, n, reject_min)
            events.append(dict(event="check", round=round_no, rebuilds_before=st["rebuilds"], **chk))
            if chk["passed"]:
                st["passed"] = True
                continue
            changed = True
            s_index = pattern.subproblems.index(sp)
            if st["rebuilds"] < max_rebuild:
                st["rebuilds"] += 1
                n_rebuild += 1
                filt = divergence_log_entry(PROCESS_FILTER, "code", [], started_at=now(), finished_at=now())
                filt["target"] = {"pattern_id": pattern.pattern_id, "subproblem_id": sp.subproblem_id}
                filt["action"] = "rebuild"
                filt["reasons"] = summarize_reasons(chk["reasons"])
                append_divergence_log(ir, [filt])
                system, user = build_rebuild_prompt(ir, card, pattern.pattern_id, sp.subproblem_id)
                new_sp, rec = call_subproblem(client, dcfg, system, user, PROCESS_REBUILD,
                                              p_index + 1, s_index + 1)
                ev = {"event": "rebuild", "round": round_no, "subproblem_id": sp.subproblem_id,
                      "attempt": st["rebuilds"], "call": rec,
                      "before": sp.to_dict(), "after": new_sp.to_dict() if new_sp else None}
                events.append(ev)
                log = divergence_log_entry(PROCESS_REBUILD, "llm", [], started_at=rec["started_at"],
                                           finished_at=rec["finished_at"],
                                           modified=[_path(p_index, s_index)] if new_sp else [])
                log["model"] = {"requested": dcfg.model}
                log["target"] = filt["target"]
                log["parsed"] = rec["parsed"]
                if new_sp is not None:
                    new_sp.subproblem_id = sp.subproblem_id
                    pattern.subproblems[s_index] = new_sp
                    _refresh(result, card, ir, num_patterns, sentences)
                append_divergence_log(ir, [log])
            else:
                pattern.subproblems.pop(s_index)
                for other in pattern.subproblems:
                    other.overlaps = [o for o in getattr(other, "overlaps", [])
                                      if o.subproblem_id != sp.subproblem_id]
                removed.append({"subproblem_id": sp.subproblem_id, "rebuilds": st["rebuilds"],
                                "reasons": summarize_reasons(chk["reasons"]), "subproblem": sp.to_dict()})
                events.append({"event": "remove", "round": round_no, "subproblem_id": sp.subproblem_id})
                _refresh(result, card, ir, num_patterns, sentences)
                log = divergence_log_entry(PROCESS_REMOVE, "code", [], started_at=now(), finished_at=now(),
                                           removed=[_path(p_index, s_index)])
                log["target"] = {"pattern_id": pattern.pattern_id, "subproblem_id": sp.subproblem_id}
                log["reasons"] = summarize_reasons(chk["reasons"])
                append_divergence_log(ir, [log])
        if changed:
            continue
        gaps = pattern_gaps(pattern, goal_ids, sentences)
        if (gaps["unassigned_goals"] or gaps["uncited_sentences"]) and n_add < max_add:
            n_add += 1
            filt = divergence_log_entry(PROCESS_FILTER, "code", [], started_at=now(), finished_at=now())
            filt["target"] = {"pattern_id": pattern.pattern_id}
            filt["action"] = "add_subproblem"
            filt["missing"] = {"unassigned_goal_ids": gaps["unassigned_goals"],
                               "uncited_contradiction_sentences": gaps["uncited_sentences"]}
            append_divergence_log(ir, [filt])
            system, user = build_add_prompt(ir, card, pattern.pattern_id)
            s_index = len(pattern.subproblems)
            new_sp, rec = call_subproblem(client, dcfg, system, user, PROCESS_ADD, p_index + 1, s_index + 1)
            events.append({"event": "add", "round": round_no, "attempt": n_add, "gaps": gaps, "call": rec,
                           "after": new_sp.to_dict() if new_sp else None})
            log = divergence_log_entry(PROCESS_ADD, "llm", [_path(p_index, s_index)] if new_sp else [],
                                       started_at=rec["started_at"], finished_at=rec["finished_at"])
            log["model"] = {"requested": dcfg.model}
            log["target"] = {"pattern_id": pattern.pattern_id}
            log["parsed"] = rec["parsed"]
            if new_sp is not None:
                new_sp.subproblem_id = _next_subproblem_id(result)
                log["target"]["subproblem_id"] = new_sp.subproblem_id
                pattern.subproblems.append(new_sp)
                _refresh(result, card, ir, num_patterns, sentences)
            append_divergence_log(ir, [log])
            continue
        break

    gaps = pattern_gaps(pattern, goal_ids, sentences)
    reasons: List[Dict[str, Any]] = []
    if gaps["unassigned_goals"]:
        reasons.append({"requirement": "②", "kind": "unassigned_goals", "detail": gaps["unassigned_goals"]})
    if gaps["uncited_sentences"]:
        reasons.append({"requirement": "⑥", "kind": "uncited_sentences", "detail": gaps["uncited_sentences"]})
    if not count_ok(pattern):
        reasons.append({"requirement": "件数", "kind": "subproblem_count",
                        "detail": sum(1 for s in pattern.subproblems if is_regular(s))})
    return {"pattern_id": pattern.pattern_id, "usable": not reasons, "unusable_reasons": reasons,
            "final_subproblem_ids": [s.subproblem_id for s in pattern.subproblems if is_regular(s)],
            "removed": removed, "n_rebuild_calls": n_rebuild, "n_add_calls": n_add, "events": events}
