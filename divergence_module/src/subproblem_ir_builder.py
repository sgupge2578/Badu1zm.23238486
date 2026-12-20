"""
subproblem_ir_builder.py
========================
部分問題版 IR の生成（作業計画の 2。改訂案の S4 の 2 つ目の段階。2026-12-21）。

S4 のフィルターの後の IR（ir_s4.json）から，使える分割軸の通常の部分問題ごとに，
元の IR と同じ項目名のレコードをコードが機械的に作る。LLM は使わない（中身は問題分割の
LLM がすでに出力しているため。写し間違いを避ける）。

形（research_context「発散の処理の流れ」の部分問題版 IR の形。11/9・11/23・12/21 に決定）:

* session_id: 元の session_id に分割軸と部分問題の ID を付けたもの。derived_from で元をたどる
* stage は "subproblem"（指導教員に確認中の案），revision は 1（解決策を書き込んだ版を 2 にする）
* objective_card の problem・objective・contradiction は部分問題の content
* 各 *_root_explanation は，部分問題の ir_evidence のうちその項目の引用だけ（元の説明を全部写すと，
  部分問題の外の情報が入るため）。target_user・value も本文は写し，説明は引用だけにする
* background は ir_evidence のうち background から引用した部分だけ
* extras・refs は元の IR から写す。log・quality・元の divergence_log は写さない
* 部分問題だけにある項目（原文の引用 quotes と根拠の引用 ir_evidence を含む）は subproblem にまとめる。目標の要素は ID だけを持たせる
  （点検の項目は，手順4 でコードが親の IR から作る。解く側に点検のものさしを見せないため）
"""

from __future__ import annotations

import copy
import json
import os
from typing import Any, Dict, List

from ir_passthrough import append_divergence_log, divergence_log_entry, now

STAGE_SUBPROBLEM = "subproblem"
SUBPROBLEM_IR_REVISION = 1
PROCESS_BUILD = "subproblem_ir/build"
SUBDIR = "subproblem_ir"

# objective_card のうち，部分問題の内容で置き換える項目と，元の IR から本文を写す項目
_CONTENT_ITEMS = ("problem", "objective", "contradiction")
_COPIED_ITEMS = ("target_user", "value")
_EXPLAINED_ITEMS = ("target_user", "problem", "contradiction", "objective", "value")
# subproblem にまとめる部分問題の項目
_SUBPROBLEM_KEYS = ("name", "description", "decomposition_axis", "search_intent", "constraints",
                    "scope_in", "scope_out", "goal_elements", "linked_ir_items", "ir_evidence")


class SubproblemIRError(Exception):
    """部分問題版 IR を作れないときの例外。"""


def _explanation_key(card: Dict[str, Any], item: str) -> str:
    """元の IR の説明配列のキー名（*_root_explanation / *_explanation の揺れ）に合わせる。"""
    if f"{item}_explanation" in card and f"{item}_root_explanation" not in card:
        return f"{item}_explanation"
    return f"{item}_root_explanation"


def _unique(values: List[str]) -> List[str]:
    out: List[str] = []
    for v in values:
        if v and v not in out:
            out.append(v)
    return out


def _evidence_of(sp: Dict[str, Any], item: str) -> List[str]:
    return _unique([e.get("quote", "") for e in sp.get("ir_evidence") or []
                    if isinstance(e, dict) and e.get("ir_item") == item])


def _content(sp: Dict[str, Any], item: str) -> str:
    value = sp.get(item)
    if isinstance(value, dict):
        return str(value.get("content") or "")
    return str(value or "")


def _quotes(sp: Dict[str, Any], item: str) -> List[str]:
    value = sp.get(item)
    if isinstance(value, dict):
        return [str(q) for q in value.get("quotes") or []]
    return []


def is_regular_dict(sp: Dict[str, Any]) -> bool:
    return sp.get("subproblem_type", "regular") != "integration"


def usable_pattern_ids(ir: Dict[str, Any]) -> List[str]:
    """フィルターで使えた分割軸。フィルターの結果がなければすべての分割軸。"""
    pd = ir.get("problem_decomposition") or {}
    flt = pd.get("filter")
    if isinstance(flt, dict) and isinstance(flt.get("usable_pattern_ids"), list):
        return list(flt["usable_pattern_ids"])
    return [p.get("pattern_id") for p in pd.get("patterns") or []]


def build_subproblem_ir(parent: Dict[str, Any], pattern: Dict[str, Any],
                        sp: Dict[str, Any], created_at: str = "") -> Dict[str, Any]:
    """部分問題 1 つから部分問題版 IR を作る。parent は S4 のフィルターの後の IR。"""
    card = parent.get("objective_card")
    if not isinstance(card, dict):
        raise SubproblemIRError("親の IR に objective_card がありません。")
    pid, sid = pattern.get("pattern_id"), sp.get("subproblem_id")
    if not pid or not sid:
        raise SubproblemIRError("分割軸か部分問題の ID がありません。")

    new_card: Dict[str, Any] = {}
    for item in _EXPLAINED_ITEMS:
        if item in _CONTENT_ITEMS:
            new_card[item] = _content(sp, item)
        else:
            new_card[item] = copy.deepcopy(card.get(item, ""))
        new_card[_explanation_key(card, item)] = _evidence_of(sp, item)
    new_card["background"] = "".join(_evidence_of(sp, "background"))
    for key in ("extras", "refs"):
        if key in card:
            new_card[key] = copy.deepcopy(card[key])

    sub: Dict[str, Any] = {k: copy.deepcopy(sp.get(k)) for k in _SUBPROBLEM_KEYS if k in sp}
    sub["quotes"] = {item: _quotes(sp, item) for item in _CONTENT_ITEMS}
    sub["pattern_name"] = pattern.get("pattern_name", "")
    sub["pattern_viewpoint"] = pattern.get("viewpoint", "")

    parent_sid = str(parent.get("session_id", ""))
    ir: Dict[str, Any] = {
        "session_id": f"{parent_sid}/{pid}/{sid}",
        "revision": SUBPROBLEM_IR_REVISION,
        "stage": STAGE_SUBPROBLEM,
        "derived_from": {"session_id": parent_sid, "revision": parent.get("revision"),
                         "pattern_id": pid, "subproblem_id": sid},
        "objective_card": new_card,
        "refs": copy.deepcopy(parent.get("refs", [])),
        "subproblem": sub,
    }
    stamp = created_at or now()
    append_divergence_log(ir, [divergence_log_entry(
        PROCESS_BUILD, "code",
        ["session_id", "revision", "stage", "derived_from", "objective_card", "refs", "subproblem"],
        started_at=stamp, finished_at=stamp)])
    return ir


def build_all(parent: Dict[str, Any]) -> List[Dict[str, Any]]:
    """使える分割軸の通常の部分問題すべてについて部分問題版 IR を作る（分割軸・部分問題の順）。"""
    pd = parent.get("problem_decomposition")
    if not isinstance(pd, dict):
        raise SubproblemIRError("親の IR に problem_decomposition がありません。")
    usable = set(usable_pattern_ids(parent))
    stamp = now()
    out: List[Dict[str, Any]] = []
    for pattern in pd.get("patterns") or []:
        if pattern.get("pattern_id") not in usable:
            continue
        for sp in pattern.get("subproblems") or []:
            if is_regular_dict(sp):
                out.append(build_subproblem_ir(parent, pattern, sp, stamp))
    if not out:
        raise SubproblemIRError("部分問題版 IR を作る部分問題がありません。")
    return out


def file_name(ir: Dict[str, Any]) -> str:
    d = ir["derived_from"]
    return f"{d['pattern_id']}_{d['subproblem_id']}.json"


def write_all(parent: Dict[str, Any], out_dir: str) -> Dict[str, Any]:
    """部分問題版 IR を out_dir/subproblem_ir/ に保存し，一覧（index.json）を返す。"""
    irs = build_all(parent)
    folder = os.path.join(out_dir, SUBDIR)
    os.makedirs(folder, exist_ok=True)
    entries = []
    for ir in irs:
        name = file_name(ir)
        with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
            json.dump(ir, f, ensure_ascii=False, indent=2)
        d, sub = ir["derived_from"], ir["subproblem"]
        entries.append({"file": name, "session_id": ir["session_id"], "pattern_id": d["pattern_id"],
                        "subproblem_id": d["subproblem_id"], "name": sub.get("name", ""),
                        "goal_elements": sub.get("goal_elements", []),
                        "contradiction_quotes": sub["quotes"]["contradiction"]})
    index = {"parent_session_id": parent.get("session_id"), "parent_revision": parent.get("revision"),
             "usable_pattern_ids": usable_pattern_ids(parent), "count": len(entries),
             "subproblem_irs": entries}
    with open(os.path.join(folder, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=2)
    return index


def unknown_strings(ir: Dict[str, Any], parent: Dict[str, Any]) -> List[str]:
    """部分問題版 IR の objective_card のうち，親の IR の部分問題・元の IR に無い文字列（確認用）。"""
    pool = json.dumps(parent, ensure_ascii=False)
    found: List[str] = []

    def walk(v: Any, where: str) -> None:
        if isinstance(v, str):
            if v and json.dumps(v, ensure_ascii=False)[1:-1] not in pool:
                found.append(where)
        elif isinstance(v, list):
            for i, x in enumerate(v):
                walk(x, f"{where}[{i}]")
        elif isinstance(v, dict):
            for k, x in v.items():
                walk(x, f"{where}.{k}")
    card = dict(ir["objective_card"])
    # background は ir_evidence の background の引用をつないだもの。つないだ文字列は元に無いので，
    # つなぎ方が一致するかと，引用（subproblem.ir_evidence）がそれぞれ元にあるかで確かめる
    background = card.pop("background", "")
    expected = "".join(_evidence_of(ir["subproblem"], "background"))
    if background != expected:
        found.append("objective_card.background")
    walk(card, "objective_card")
    walk(ir["subproblem"], "subproblem")
    return found


if __name__ == "__main__":
    # 単体動作確認用（python src/subproblem_ir_builder.py <ir_s4.json> <出力先>）
    import sys
    with open(sys.argv[1], encoding="utf-8") as f:
        parent_ir = json.load(f)
    idx = write_all(parent_ir, sys.argv[2] if len(sys.argv) > 2 else ".")
    print(f"{idx['count']} 件の部分問題版 IR を作りました。")
