"""
common_view.py
==============
8 要件に基づく評価（PLAN.md）で使う共通の処理。

- 両版の分割結果を，PLAN.md 2.1 の「共通の表示」にそろえる（版によってある項目・ない項目は見せない）
- 予備判定（PLAN.md 変更3）の項目（E1・E2・E6・E7・E8・E9・E10・E13）を組み立てる
- 判定の出力からラベルを取り出し，根拠の引用が入力の一部かを確かめる

前回の比較の処理（experiments/decomposer_v2/evalcommon.py）は読み込んで使い，変更しない。
"""

import os
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(EXP, "decomposer_v2"))

import evalcommon as ec  # noqa: E402  （src/ も sys.path に入る）
from problem_decomposer import _squash  # noqa: E402

ROOT = ec.ROOT
RUNS_DIR = os.path.join(EXP, "decomposer_v2", "runs")
PILOT_PROMPTS = os.path.join(HERE, "pilot", "prompts.md")
PILOT_SEED = 20261103

JUDGES = ("E1", "E2", "E6", "E7", "E8", "E9", "E10", "E13")
SWAP_JUDGES = ("E8", "E9")

LABELS: Dict[str, List[str]] = {
    "E1": ["condition_only", "target"],
    "E2": ["single", "mixed"],
    "E6": ["almost_whole", "part"],
    "E7": ["clear", "unclear"],
    "E8": ["almost_same", "partial", "different"],
    "E9": ["both", "one_side", "neither"],
    "E10": ["consistent", "conflict"],
    "E13": ["full", "one_side", "none"],
}
LABEL_JA: Dict[str, Dict[str, str]] = {
    "E1": {"condition_only": "条件・様子だけ", "target": "達成する対象を含む"},
    "E2": {"single": "目標は1つ", "mixed": "別の目標が混ざる"},
    "E6": {"almost_whole": "ほぼ同じ", "part": "一部を扱う"},
    "E7": {"clear": "調査の単位として成立", "unclear": "何を調べるか決まらない"},
    "E8": {"almost_same": "ほぼ同じ", "partial": "一部重なる", "different": "重ならない"},
    "E9": {"both": "両方で扱う", "one_side": "片方だけで扱う", "neither": "どちらも扱わない"},
    "E10": {"consistent": "食い違いはない", "conflict": "食い違いがある"},
    "E13": {"full": "反映されている", "one_side": "片側だけ", "none": "反映されていない"},
}
INVALID = ec.INVALID


# --------------------------------------------------------------------------- #
# プロンプト
# --------------------------------------------------------------------------- #
def load_prompts(path: str = PILOT_PROMPTS) -> Dict[str, str]:
    with open(path, encoding="utf-8") as f:
        text = f.read()
    blocks = dict(re.findall(r"```text (\S+)\n(.*?)\n```", text, re.S))
    for name in ("judge-system",) + JUDGES:
        if name not in blocks:
            raise ValueError(f"{path} に判定プロンプト {name} がありません")
    return blocks


# --------------------------------------------------------------------------- #
# 共通の表示（PLAN.md 2.1）
# --------------------------------------------------------------------------- #
def _quoted(quotes: List[str]) -> str:
    return "".join(f"「{q}」" for q in quotes) if quotes else "（なし）"


def _list(items: List[str]) -> str:
    return "\n".join(f"  - {x}" for x in items) if items else "  （なし）"


def scope_out_texts(sp: Dict[str, Any]) -> List[str]:
    """扱わないことの内容だけ（第1版の subproblem_ids は見せない）。"""
    out = []
    for it in sp.get("scope_out") or []:
        out.append(str(it.get("content", "")) if isinstance(it, dict) else str(it))
    return out


def render_subproblem(sp: Dict[str, Any], with_contradiction: bool = True) -> str:
    lines = [
        f"- 名前: {sp.get('name', '')}",
        f"- 説明: {sp.get('description', '')}",
        f"- 検索意図: {sp.get('search_intent', '')}",
        f"- problem: {ec.field_content(sp, 'problem')}（引用: {_quoted(ec.field_quotes(sp, 'problem'))}）",
        f"- objective: {ec.field_content(sp, 'objective')}（引用: {_quoted(ec.field_quotes(sp, 'objective'))}）",
    ]
    if with_contradiction:
        # 第2版は contradiction の内容が原文の文そのままになるので，内容は見せず引用だけを見せる（2.2）
        lines.append(f"- contradiction の引用: {_quoted(ec.field_quotes(sp, 'contradiction'))}")
    lines.append("- 扱うこと:\n" + _list(sp.get("scope_in") or []))
    lines.append("- 扱わないこと:\n" + _list(scope_out_texts(sp)))
    return "\n".join(lines)


def _bullets(items: List[str]) -> str:
    return "\n".join(f"- {x}" for x in items) if items else "（なし）"


# --------------------------------------------------------------------------- #
# 判定の項目
# --------------------------------------------------------------------------- #
def _item(judge: str, item_id: str, version: str, run: str, meta: Dict[str, Any],
          values: Optional[Dict[str, str]]) -> Dict[str, Any]:
    return {"item_id": item_id, "judge": judge, "version": version, "run": run, "meta": meta, "values": values}


def build_items(runs: List[Dict[str, Any]], card) -> Dict[str, List[Dict[str, Any]]]:
    """予備判定の項目を作る。values には版が分かる情報（版名・ID・版で違う項目名）を入れない。"""
    items: Dict[str, List[Dict[str, Any]]] = {j: [] for j in JUDGES}
    for r in runs:
        v, run, data = r["version"], r["run"], r["data"]
        base = f"{v}-{run}"
        for el in ec.elements_of(data):
            vals = {"content": el["content"], "quotes": " ／ ".join(el["quotes"]) or "（なし）"}
            meta = {"element_id": el["id"], "content": el["content"], "quotes": el["quotes"],
                    "conditions": el["conditions"]}
            for j in ("E1", "E2"):
                items[j].append(_item(j, f"{j}-{base}-{el['id']}", v, run, meta, dict(vals)))

        pats = data.get("patterns", [])
        regs = [(p.get("pattern_id"), ec.regular_subproblems(p)) for p in pats]
        for pid, sps in regs:
            for sp in sps:
                sid = sp.get("subproblem_id")
                meta = {"pattern_id": pid, "subproblem_id": sid, "name": sp.get("name", "")}
                items["E6"].append(_item("E6", f"E6-{base}-{sid}", v, run, meta, {
                    "ir_problem": card.problem, "ir_objective": card.objective,
                    "ir_contradiction": card.contradiction, "sp": render_subproblem(sp)}))
                items["E7"].append(_item("E7", f"E7-{base}-{sid}", v, run, meta,
                                         {"sp": render_subproblem(sp)}))
                items["E10"].append(_item("E10", f"E10-{base}-{sid}", v, run, meta, {
                    "scope_in": _bullets(sp.get("scope_in") or []),
                    "scope_out": _bullets(scope_out_texts(sp))}))
                for qi, q in enumerate(ec.field_quotes(sp, "contradiction")):
                    items["E13"].append(_item("E13", f"E13-{base}-{sid}-{qi}", v, run,
                                              dict(meta, quote=q), {
                                                  "quote": q,
                                                  "sp_no_contradiction": render_subproblem(sp, False)}))

        # E8：同じパターン内の組（④-1）と，異なるパターンの組（多様性）
        for i, (pid_a, sps_a) in enumerate(regs):
            for x in range(len(sps_a)):
                for y in range(x + 1, len(sps_a)):
                    a, b = sps_a[x], sps_a[y]
                    items["E8"].append(_pair_item(base, v, run, "within", pid_a, a, pid_a, b))
            for pid_b, sps_b in regs[i + 1:]:
                for a in sps_a:
                    for b in sps_b:
                        items["E8"].append(_pair_item(base, v, run, "cross", pid_a, a, pid_b, b))

        # E9：第2版の通常の部分問題の overlaps だけ（PLAN.md 変更2，案 A）
        if v == "v2":
            for rec in ec.overlap_records(data):
                if ec.is_integration(rec["from"]):
                    continue
                meta = {"pattern_id": rec["pattern_id"], "from_id": rec["from"].get("subproblem_id"),
                        "to_id": rec["to_id"], "content": rec["content"]}
                iid = f"E9-{base}-{meta['from_id']}-{rec['to_id']}-{rec['index']}"
                to = rec["to"]
                if to is None or ec.is_integration(to):
                    meta["excluded"] = "相手が同じパターンの通常の部分問題でない"
                    items["E9"].append(_item("E9", iid, v, run, meta, None))
                    continue
                sa, sb = ec._sp_summary(rec["from"]), ec._sp_summary(to)
                items["E9"].append(_item("E9", iid, v, run, meta, {
                    "content": rec["content"],
                    **{f"a_{k}": x for k, x in sa.items()}, **{f"b_{k}": x for k, x in sb.items()}}))
    return items


def _pair_item(base, v, run, scope, pid_a, a, pid_b, b) -> Dict[str, Any]:
    sid_a, sid_b = a.get("subproblem_id"), b.get("subproblem_id")
    return _item("E8", f"E8-{base}-{sid_a}-{sid_b}", v, run,
                 {"scope": scope, "a_pattern": pid_a, "b_pattern": pid_b, "a_id": sid_a, "b_id": sid_b,
                  "a_name": a.get("name", ""), "b_name": b.get("name", "")},
                 {"a_sp": render_subproblem(a), "b_sp": render_subproblem(b)})


def judgeable(item: Dict[str, Any]) -> bool:
    return item.get("values") is not None


def render(item: Dict[str, Any], prompts: Dict[str, str], swapped: bool = False
           ) -> Tuple[str, str, Dict[str, str]]:
    values = ec.swap_ab(item["values"]) if swapped else dict(item["values"])
    return prompts["judge-system"], ec.fill(prompts[item["judge"]], values), values


# --------------------------------------------------------------------------- #
# 判定の出力
# --------------------------------------------------------------------------- #
def parse_label(judge: str, out: Any) -> str:
    if judge == "E9":
        return ec.parse_label("J2", out)
    if not isinstance(out, dict):
        return INVALID
    label = str(out.get("label") or "").strip()
    return label if label in LABELS[judge] else INVALID


def _contains(hay: str, quote: str) -> bool:
    q = _squash(quote)
    return bool(q) and q in _squash(hay)


def _strs(x: Any) -> List[str]:
    if isinstance(x, list):
        return [str(s) for s in x if str(s or "").strip()]
    return [str(x)] if str(x or "").strip() else []


def check_evidence(judge: str, out: Any, values: Dict[str, str]) -> Dict[str, Any]:
    """根拠の引用が，判定に渡した入力の一部かを確かめる。空の引用は確かめない。"""
    checks: List[Tuple[str, str, bool]] = []
    if isinstance(out, dict):
        if judge == "E1":
            for e in _strs(out.get("evidence")):
                checks.append(("evidence", e, _contains(values["content"], e)))
        elif judge == "E2":
            for e in _strs(out.get("goals")):
                checks.append(("goals", e, _contains(values["content"], e)))
        elif judge == "E6":
            hay = values["ir_problem"] + values["ir_objective"] + values["ir_contradiction"]
            for e in _strs(out.get("missing")):
                checks.append(("missing", e, _contains(hay, e)))
        elif judge == "E7":
            for e in _strs(out.get("evidence")):
                checks.append(("evidence", e, _contains(values["sp"], e)))
        elif judge == "E8":
            for pair in out.get("common") or []:
                if isinstance(pair, dict):
                    for side in ("a", "b"):
                        for e in _strs(pair.get(side)):
                            checks.append((f"common.{side}", e, _contains(values[f"{side}_sp"], e)))
        elif judge == "E9":
            return ec.check_evidence("J2", out, values)
        elif judge == "E10":
            for pair in out.get("conflicts") or []:
                if isinstance(pair, dict):
                    for side in ("scope_in", "scope_out"):
                        for e in _strs(pair.get(side)):
                            checks.append((f"conflicts.{side}", e, _contains(values[side], e)))
        elif judge == "E13":
            for e in _strs(out.get("evidence")):
                checks.append(("evidence", e, _contains(values["sp_no_contradiction"], e)))
    return {"total": len(checks), "ng": sum(1 for c in checks if not c[2]),
            "items": [{"field": f, "quote": q, "ok": ok} for f, q, ok in checks]}


majority = ec.majority
agreement = ec.agreement
load_runs = ec.load_runs
load_judgments = ec.load_judgments
