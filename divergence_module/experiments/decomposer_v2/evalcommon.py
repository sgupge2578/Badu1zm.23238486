"""
evalcommon.py
=============
判定（judge.py）・集計（analyze.py）・人による確認（sample_human.py / kappa.py）で共通に使う処理。

- PLAN.md から判定プロンプトを読み込む（計画と実行で文面がずれないように）
- 保存した分割結果（runs/<版>/run<N>/problem_decomposition.json）を読み込む
- 判定の項目（J1〜J4）を作り，版が分かる情報を除いた入力を組み立てる
- 判定の出力からラベルを取り出し，根拠の引用を確かめ，3 回の判定から代表の判定を決める
"""

import json
import os
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))  # divergence_module/
sys.path.insert(0, os.path.join(ROOT, "src"))

from problem_decomposer import _squash  # noqa: E402
from problem_decomposer_v2 import _item_parts, locate_quote, split_sentences  # noqa: E402

PLAN_PATH = os.path.join(HERE, "PLAN.md")
VERSIONS = ("v1", "v2")
JUDGES = ("J1", "J2", "J3", "J4")
SEED = 20261019

# 判定ごとのラベル（出力の値）と，表示名
LABELS: Dict[str, List[str]] = {
    "J1": ["condition_only", "target"],
    "J2": ["both", "one_side", "neither"],
    "J3": ["almost_same", "partial", "different"],
    "J4": ["almost_whole", "part"],
}
LABEL_JA: Dict[str, str] = {
    "condition_only": "条件・様子だけ", "target": "達成する対象を含む",
    "both": "両方で扱う", "one_side": "片方だけで扱う", "neither": "どちらも扱わない",
    "almost_same": "ほぼ同じ", "partial": "一部重なる", "different": "異なる",
    "almost_whole": "ほぼ同じ", "part": "一部を扱う",
}
INVALID = "invalid"


# --------------------------------------------------------------------------- #
# プロンプト
# --------------------------------------------------------------------------- #
def load_prompts(plan_path: str = PLAN_PATH) -> Dict[str, str]:
    """PLAN.md の ```text <名前> ブロックを読み込む。"""
    with open(plan_path, encoding="utf-8") as f:
        text = f.read()
    blocks = dict(re.findall(r"```text (\S+)\n(.*?)\n```", text, re.S))
    for name in ("judge-system",) + JUDGES:
        if name not in blocks:
            raise ValueError(f"PLAN.md に判定プロンプト {name} がありません")
    return blocks


def fill(template: str, values: Dict[str, str]) -> str:
    """{name} を値で置き換える（JSON の波括弧を壊さないよう format は使わない）。"""
    out = template
    for k, v in values.items():
        out = out.replace("{" + k + "}", v)
    left = re.findall(r"\{([a-z_]+)\}", out)
    if left:
        raise ValueError(f"埋められていない項目があります: {left}")
    return out


# --------------------------------------------------------------------------- #
# 分割結果の読み込みと，版に依存しない取り出し
# --------------------------------------------------------------------------- #
def load_runs(runs_dir: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """成功した試行と失敗した試行の一覧を返す。成功＝problem_decomposition.json があり failed.json がない。"""
    ok, failed = [], []
    for version in VERSIONS:
        vdir = os.path.join(runs_dir, version)
        if not os.path.isdir(vdir):
            continue
        names = sorted((d for d in os.listdir(vdir) if re.fullmatch(r"run\d+", d)),
                       key=lambda d: int(d[3:]))
        for name in names:
            d = os.path.join(vdir, name)
            jp = os.path.join(d, "problem_decomposition.json")
            if os.path.exists(os.path.join(d, "failed.json")) or not os.path.exists(jp):
                info = {"version": version, "run": name}
                fp = os.path.join(d, "failed.json")
                if os.path.exists(fp):
                    with open(fp, encoding="utf-8") as f:
                        info.update(json.load(f))
                failed.append(info)
                continue
            with open(jp, encoding="utf-8") as f:
                data = json.load(f)
            ok.append({"version": version, "run": name, "data": data})
    return ok, failed


def elements_of(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """目標の要素を {id, content, quotes, conditions} にそろえる（第1版は element / quote）。"""
    out = []
    for el in (data.get("ir_analysis") or {}).get("objective_elements") or []:
        if "content" in el:
            out.append({"id": el.get("id", ""), "content": el.get("content", ""),
                        "quotes": list(el.get("quotes") or []), "conditions": list(el.get("conditions") or [])})
        else:
            out.append({"id": el.get("id", ""), "content": el.get("element", ""),
                        "quotes": [el.get("quote", "")] if el.get("quote") else [], "conditions": []})
    return out


def is_integration(sp: Dict[str, Any]) -> bool:
    return sp.get("subproblem_type") == "integration"


def regular_subproblems(pattern: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [sp for sp in pattern.get("subproblems", []) if not is_integration(sp)]


def field_content(sp: Dict[str, Any], name: str) -> str:
    v = sp.get(name) or {}
    return str(v.get("content", "")) if isinstance(v, dict) else str(v)


def field_quotes(sp: Dict[str, Any], name: str) -> List[str]:
    v = sp.get(name) or {}
    return list(v.get("quotes") or []) if isinstance(v, dict) else []


def bullets(items: List[str]) -> str:
    """J3 の扱うこと（箇条書き）。"""
    return "\n".join(f"- {x}" for x in items) if items else "（なし）"


def inline(items: List[str]) -> str:
    """J2・J4 の扱うこと（「- 扱うこと: 」の後ろに 1 行で並べる）。"""
    return " / ".join(items) if items else "（なし）"


def overlap_records(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """重なりの記録（Q2・J2）。第1版は scope_out の ID 付きの項目（ID ごと），第2版は overlaps。"""
    recs = []
    for pattern in data.get("patterns", []):
        by_id = {sp.get("subproblem_id"): sp for sp in pattern.get("subproblems", [])}
        for sp in pattern.get("subproblems", []):
            pairs: List[Tuple[str, str]] = []
            if "overlaps" in sp:
                pairs = [(ov.get("subproblem_id", ""), ov.get("content", "")) for ov in sp.get("overlaps") or []]
            else:
                for it in sp.get("scope_out") or []:
                    if isinstance(it, dict):
                        for oid in it.get("subproblem_ids") or []:
                            pairs.append((oid, it.get("content", "")))
            for i, (oid, content) in enumerate(pairs):
                partner = by_id.get(oid)
                recs.append({"pattern_id": pattern.get("pattern_id"), "from": sp, "to_id": oid,
                             "to": partner if (partner is not None and oid != sp.get("subproblem_id")) else None,
                             "content": content, "index": i})
    return recs


# --------------------------------------------------------------------------- #
# 判定の項目
# --------------------------------------------------------------------------- #
def _sp_summary(sp: Dict[str, Any]) -> Dict[str, str]:
    return {"name": sp.get("name", ""), "description": sp.get("description", ""),
            "objective": field_content(sp, "objective"), "scope_in": inline(sp.get("scope_in") or [])}


def build_items(runs: List[Dict[str, Any]], card) -> Dict[str, List[Dict[str, Any]]]:
    """判定の項目を作る。各項目は item_id・judge・version・run・meta と，入力の値（values）を持つ。

    values には版が分かる情報（版名・ファイル名・パターン ID・部分問題 ID・版で違う項目名）を入れない。
    J2・J3 の values は A・B の順で持ち，判定のときに無作為に入れ替える（render）。
    """
    items: Dict[str, List[Dict[str, Any]]] = {j: [] for j in JUDGES}
    for r in runs:
        v, run, data = r["version"], r["run"], r["data"]
        base = f"{v}-{run}"
        for el in elements_of(data):
            items["J1"].append({
                "item_id": f"J1-{base}-{el['id']}", "judge": "J1", "version": v, "run": run,
                "meta": {"element_id": el["id"], "content": el["content"], "conditions": el["conditions"],
                         "quotes": el["quotes"]},
                "values": {"content": el["content"], "quotes": " ／ ".join(el["quotes"]) or "（なし）"},
            })
        for rec in overlap_records(data):
            meta = {"pattern_id": rec["pattern_id"], "from_id": rec["from"].get("subproblem_id"),
                    "to_id": rec["to_id"], "content": rec["content"]}
            item = {"item_id": f"J2-{base}-{meta['from_id']}-{rec['to_id']}-{rec['index']}", "judge": "J2",
                    "version": v, "run": run, "meta": meta}
            if rec["to"] is None:
                item["meta"]["partner_missing"] = True
                item["values"] = None
            else:
                a, b = _sp_summary(rec["from"]), _sp_summary(rec["to"])
                item["values"] = {"content": rec["content"],
                                  **{f"a_{k}": x for k, x in a.items()}, **{f"b_{k}": x for k, x in b.items()}}
            items["J2"].append(item)
        pats = data.get("patterns", [])
        for i in range(len(pats)):
            for j in range(i + 1, len(pats)):
                for a in regular_subproblems(pats[i]):
                    for b in regular_subproblems(pats[j]):
                        items["J3"].append({
                            "item_id": f"J3-{base}-{a.get('subproblem_id')}-{b.get('subproblem_id')}",
                            "judge": "J3", "version": v, "run": run,
                            "meta": {"a_pattern": pats[i].get("pattern_id"), "b_pattern": pats[j].get("pattern_id"),
                                     "a_id": a.get("subproblem_id"), "b_id": b.get("subproblem_id"),
                                     "same_goal_set": sorted(a.get("goal_elements") or [])
                                     == sorted(b.get("goal_elements") or [])},
                            "values": {"a_scope_in": bullets(a.get("scope_in") or []),
                                       "b_scope_in": bullets(b.get("scope_in") or [])},
                        })
        for p in pats:
            for sp in p.get("subproblems", []):
                items["J4"].append({
                    "item_id": f"J4-{base}-{sp.get('subproblem_id')}", "judge": "J4", "version": v, "run": run,
                    "meta": {"pattern_id": p.get("pattern_id"), "subproblem_id": sp.get("subproblem_id"),
                             "integration": is_integration(sp), "name": sp.get("name", "")},
                    "values": {"ir_problem": card.problem, "ir_objective": card.objective,
                               "name": sp.get("name", ""), "description": sp.get("description", ""),
                               "problem": field_content(sp, "problem"),
                               "objective": field_content(sp, "objective"),
                               "scope_in": inline(sp.get("scope_in") or [])},
                })
    return items


def judgeable(item: Dict[str, Any]) -> bool:
    return item.get("values") is not None


def swap_ab(values: Dict[str, str]) -> Dict[str, str]:
    out = {}
    for k, x in values.items():
        if k.startswith("a_"):
            out["b_" + k[2:]] = x
        elif k.startswith("b_"):
            out["a_" + k[2:]] = x
        else:
            out[k] = x
    return out


def render(item: Dict[str, Any], prompts: Dict[str, str], swapped: bool = False) -> Tuple[str, str, Dict[str, str]]:
    """判定の system / user プロンプトと，入力の値（入れ替え後）を返す。"""
    values = swap_ab(item["values"]) if swapped else dict(item["values"])
    return prompts["judge-system"], fill(prompts[item["judge"]], values), values


# --------------------------------------------------------------------------- #
# 判定の出力
# --------------------------------------------------------------------------- #
def _as_bool(x: Any) -> Optional[bool]:
    if isinstance(x, bool):
        return x
    if isinstance(x, str) and x.strip().lower() in ("true", "false"):
        return x.strip().lower() == "true"
    return None


def parse_label(judge: str, out: Any) -> str:
    """判定の出力からラベルを取り出す。選択肢にない場合は invalid。"""
    if not isinstance(out, dict):
        return INVALID
    if judge == "J2":
        a, b = _as_bool(out.get("a_handles")), _as_bool(out.get("b_handles"))
        if a is None or b is None:
            return INVALID
        return "both" if a and b else ("neither" if not a and not b else "one_side")
    label = str(out.get("label") or "").strip()
    return label if label in LABELS[judge] else INVALID


def _contains(hay: str, quote: str) -> bool:
    q = _squash(quote)
    return bool(q) and q in _squash(hay)


def check_evidence(judge: str, out: Any, values: Dict[str, str]) -> Dict[str, Any]:
    """根拠の引用が，判定に渡した入力の一部かを確かめる（PLAN.md 3.3）。空の引用は確かめない。"""
    checks: List[Tuple[str, str, bool]] = []
    if not isinstance(out, dict):
        return {"total": 0, "ng": 0, "items": []}
    if judge == "J1":
        e = str(out.get("evidence") or "")
        if e:
            checks.append(("evidence", e, _contains(values["content"], e)))
    elif judge == "J2":
        for side in ("a", "b"):
            e = str(out.get(f"evidence_{side}") or "")
            if e:
                hay = values[f"{side}_description"] + values[f"{side}_objective"] + values[f"{side}_scope_in"]
                checks.append((f"evidence_{side}", e, _contains(hay, e)))
    elif judge == "J3":
        for pair in out.get("common") or []:
            if not isinstance(pair, dict):
                continue
            for side in ("a", "b"):
                e = str(pair.get(side) or "")
                if e:
                    checks.append((f"common.{side}", e, _contains(values[f"{side}_scope_in"], e)))
    elif judge == "J4":
        e = str(out.get("missing") or "")
        if e:
            checks.append(("missing", e, _contains(values["ir_problem"] + values["ir_objective"], e)))
    return {"total": len(checks), "ng": sum(1 for c in checks if not c[2]),
            "items": [{"field": f, "quote": q, "ok": ok} for f, q, ok in checks]}


def majority(labels: List[str]) -> Tuple[Optional[str], str]:
    """3 回の判定から代表の判定を決める。2 回以上同じ（有効な）判定なら確定，そうでなければ判定保留。

    無効（invalid）どうしは一致とみなさない。
    """
    counts: Dict[str, int] = {}
    for lb in labels:
        if lb != INVALID:
            counts[lb] = counts.get(lb, 0) + 1
    best = [k for k, n in counts.items() if n >= 2]
    if best:
        return best[0], "confirmed"
    return None, "hold"


def agreement(labels: List[str]) -> Tuple[bool, float]:
    """3 回とも同じか，と組ごとの一致の平均（無効どうしは一致としない）。"""
    pairs = [(0, 1), (0, 2), (1, 2)]
    same = [labels[i] == labels[j] and labels[i] != INVALID for i, j in pairs]
    return all(same), sum(same) / len(pairs)


def load_judgments(judg_dir: str) -> Dict[str, Dict[int, Dict[str, Any]]]:
    """judgments/*.jsonl を {item_id: {rep: 記録}} にする。"""
    out: Dict[str, Dict[int, Dict[str, Any]]] = {}
    if not os.path.isdir(judg_dir):
        return out
    for name in sorted(os.listdir(judg_dir)):
        if not name.endswith(".jsonl"):
            continue
        with open(os.path.join(judg_dir, name), encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rec = json.loads(line)
                    out.setdefault(rec["item_id"], {})[rec["rep"]] = rec
    return out


def representative(items: Dict[str, List[Dict[str, Any]]], judgments, repeats: int = 3
                   ) -> Dict[str, Dict[str, Any]]:
    """項目ごとの 3 回の判定・代表の判定・一致を返す。判定が repeats 回そろっていない項目は missing。"""
    out: Dict[str, Dict[str, Any]] = {}
    for j in JUDGES:
        for it in items[j]:
            if not judgeable(it):
                continue
            recs = judgments.get(it["item_id"], {})
            labels = [recs[r]["label"] for r in range(1, repeats + 1) if r in recs]
            if len(labels) < repeats:
                out[it["item_id"]] = {"status": "missing", "labels": labels}
                continue
            rep, status = majority(labels)
            all3, pair = agreement(labels)
            out[it["item_id"]] = {"status": status, "label": rep, "labels": labels,
                                  "all3": all3, "pairwise": pair,
                                  "evidence_ng": sum(recs[r].get("evidence", {}).get("ng", 0)
                                                     for r in range(1, repeats + 1)),
                                  "evidence_total": sum(recs[r].get("evidence", {}).get("total", 0)
                                                        for r in range(1, repeats + 1))}
    return out


# --------------------------------------------------------------------------- #
# IR の補助（集計用）
# --------------------------------------------------------------------------- #
def source_items(sp: Dict[str, Any], card) -> List[str]:
    """引用元の IR 項目（Q7）。両版で同じ規則（PLAN.md 4 章）で求める。"""
    found = set()
    for name in ("problem", "objective", "contradiction"):
        for q in field_quotes(sp, name):
            if locate_quote(card, name, q).status == "ok":
                found.add(name)
    for ev in sp.get("ir_evidence") or []:
        if isinstance(ev, dict) and locate_quote(card, ev.get("ir_item", ""), ev.get("quote", "")).status == "ok":
            found.add(ev.get("ir_item", ""))
    return sorted(found)


def contradiction_sentence_keys(card) -> List[str]:
    return [_squash(s).rstrip("。") for s in split_sentences(card.contradiction)]


def item_texts(card) -> Dict[str, str]:
    return {k: t + e for k, (t, e) in _item_parts(card).items()}
