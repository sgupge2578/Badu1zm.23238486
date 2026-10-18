"""
analyze.py
==========
第1版と第2版の分割結果を，PLAN.md の指標（P1〜P6，Q1〜Q8）で集計する。
divergence_module/ から実行する:

    .venv/bin/python experiments/decomposer_v2/analyze.py

出力: analysis.md（表）と analysis.json（集計の値）。
判定（J1〜J4）を使う指標は，judgments/ の 3 回の判定の代表判定を使う。
判定の結果は「事前に定めた基準に基づく LLM 評価」である。
"""

import argparse
import json
import os
import sys
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import evalcommon as ec  # noqa: E402
from problem_decomposer import _squash  # noqa: E402

VALUE_WORDS = ["こだわ", "重視", "大切", "守", "保持", "維持", "優先", "価値観", "志向", "納得", "満足",
               "好み", "したい", "避けたい"]
LO, HI = 2, 6


def pct(a: int, b: int) -> str:
    return f"{a}/{b}（{100 * a / b:.0f}%）" if b else f"{a}/0（評価対象なし）"


# --------------------------------------------------------------------------- #
# プログラムで数える指標
# --------------------------------------------------------------------------- #
def p1_quotes(data, card) -> Dict[str, int]:
    """P1：共通の規則（第1版の validate_decomposition と同じ）での引用の一致。"""
    items = ec.item_texts(card)
    whole = "".join(items.values())
    main_text = {k: _squash(getattr(card, k)) for k in ("problem", "objective", "contradiction")}
    total = ok = 0

    def check(q: str, hay: str) -> None:
        nonlocal total, ok
        total += 1
        s = _squash(q)
        ok += int(bool(s) and s in hay)

    for el in ec.elements_of(data):
        for q in el["quotes"] or [""]:
            check(q, main_text["objective"])
    for p in data.get("patterns", []):
        for ev in p.get("viewpoint_evidence") or []:
            check(ev.get("quote", "") if isinstance(ev, dict) else str(ev), whole)
        for sp in p.get("subproblems", []):
            for name in ("problem", "objective", "contradiction"):
                for q in ec.field_quotes(sp, name):
                    check(q, main_text[name])
            for ev in sp.get("ir_evidence") or []:
                check(ev.get("quote", ""), items.get(ev.get("ir_item", ""), whole))
    return {"total": total, "ok": ok}


def subproblem_counts(data) -> Dict[str, Any]:
    reg = {p["pattern_id"]: len(ec.regular_subproblems(p)) for p in data.get("patterns", [])}
    allc = {p["pattern_id"]: len(p.get("subproblems", [])) for p in data.get("patterns", [])}
    return {"regular": reg, "all": allc}


def p5_constraints(data) -> Dict[str, Any]:
    total, hits = 0, []
    for p in data.get("patterns", []):
        for sp in p.get("subproblems", []):
            for c in sp.get("constraints") or []:
                total += 1
                words = [w for w in VALUE_WORDS if w in c]
                if words:
                    hits.append({"where": f"{p['pattern_id']}/{sp['subproblem_id']}", "text": c, "words": words})
    return {"total": total, "hits": hits}


def p6_coverage(data) -> Dict[str, Any]:
    ids = [el["id"] for el in ec.elements_of(data)]
    out = {}
    for p in data.get("patterns", []):
        assigned = {g for sp in ec.regular_subproblems(p) for g in sp.get("goal_elements") or []}
        all_assigned = {g for sp in p.get("subproblems", []) for g in sp.get("goal_elements") or []}
        out[p["pattern_id"]] = {"unassigned": [g for g in ids if g not in assigned],
                                "unknown": sorted(g for g in all_assigned if g not in ids)}
    return out


def q6_contradiction(data, card) -> Dict[str, Any]:
    keys = set(ec.contradiction_sentence_keys(card))
    total, ng = 0, []
    for p in data.get("patterns", []):
        for sp in p.get("subproblems", []):
            for q in ec.field_quotes(sp, "contradiction"):
                total += 1
                if _squash(q).rstrip("。") not in keys:
                    ng.append({"where": f"{p['pattern_id']}/{sp['subproblem_id']}", "quote": q})
    return {"total": total, "ng": ng}


def q7_linked(data, card) -> Dict[str, Any]:
    total, ok, ng = 0, 0, []
    for p in data.get("patterns", []):
        for sp in p.get("subproblems", []):
            total += 1
            src = ec.source_items(sp, card)
            linked = sorted(set(sp.get("linked_ir_items") or []))
            if linked == src:
                ok += 1
            else:
                ng.append({"where": f"{p['pattern_id']}/{sp['subproblem_id']}", "linked": linked, "source": src})
    return {"total": total, "ok": ok, "ng": ng}


def q5_integration(data) -> List[Dict[str, Any]]:
    out = []
    integ_v = (data.get("validation") or {}).get("integration", {}).get("per_pattern", {})
    for p in data.get("patterns", []):
        for sp in p.get("subproblems", []):
            if ec.is_integration(sp):
                probs = [pr["kind"] for pr in integ_v.get(p["pattern_id"], {}).get("problems", [])
                         if pr.get("subproblem_id") == sp["subproblem_id"]]
                out.append({"pattern_id": p["pattern_id"], "subproblem_id": sp["subproblem_id"],
                            "name": sp.get("name", ""), "related": sp.get("related_subproblem_ids") or [],
                            "contradiction_quotes": ec.field_quotes(sp, "contradiction"),
                            "problems": probs})
    return out


# --------------------------------------------------------------------------- #
# 判定を使う指標
# --------------------------------------------------------------------------- #
def q3_classify(items_j3, reps) -> Dict[str, Dict[str, Any]]:
    """修正1・修正8：部分問題ごとに，類似相手あり／なし／判定不能に分ける。キーは (版, 実行, 部分問題 ID)。"""
    per: Dict[tuple, List[Optional[str]]] = defaultdict(list)
    for it in items_j3:
        r = reps.get(it["item_id"])
        lab = r["label"] if r and r["status"] == "confirmed" else None
        for side in ("a_id", "b_id"):
            per[(it["version"], it["run"], it["meta"][side])].append(lab)
    out = {}
    for key, labs in per.items():
        if "almost_same" in labs:
            cls = "あり"
        elif any(lb is None for lb in labs):
            cls = "判定不能"
        else:
            cls = "なし"
        out["|".join(key)] = {"class": cls, "n_pairs": len(labs)}
    return out


def run_info(runs_dir: str) -> List[Dict[str, Any]]:
    p = os.path.join(runs_dir, "trials.json")
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def analyze(runs_dir: str, judg_dir: str, card) -> Dict[str, Any]:
    runs, failed = ec.load_runs(runs_dir)
    items = ec.build_items(runs, card)
    reps = ec.representative(items, ec.load_judgments(judg_dir))
    by_v = {v: [r for r in runs if r["version"] == v] for v in ec.VERSIONS}
    res: Dict[str, Any] = {"trials": run_info(runs_dir), "failed": failed,
                           "n_ok": {v: len(by_v[v]) for v in ec.VERSIONS}}

    # ---- プログラムの指標 ----
    per_run: Dict[str, Dict[str, Any]] = {}
    for r in runs:
        d = r["data"]
        v = d.get("validation") or {}
        per_run[f"{r['version']}|{r['run']}"] = {
            "P1": p1_quotes(d, card),
            "P1_own": {"total": v.get("quotes", {}).get("total"), "ok": v.get("quotes", {}).get("ok")},
            "P2": len(d.get("patterns", [])),
            "P3": subproblem_counts(d),
            "P4": (v.get("ids") or {}).get("duplicate_ids_in_llm_output", []),
            "P5": p5_constraints(d),
            "P6": p6_coverage(d),
            "n_elements": len(ec.elements_of(d)),
            "Q5": q5_integration(d),
            "Q6": q6_contradiction(d, card),
            "Q7": q7_linked(d, card),
            "scope_out_with_ids_v2": sum(1 for p in d.get("patterns", []) for sp in p.get("subproblems", [])
                                         for it in sp.get("scope_out") or []
                                         if isinstance(it, dict) and it.get("subproblem_ids"))
            if r["version"] == "v2" else None,
            "elements": ec.elements_of(d),
            "models": {"decomposition": d.get("model"), "temperature": d.get("temperature"),
                       "prompt_version": d.get("prompt_version"), "v2_flags": d.get("v2_flags")},
        }
    res["per_run"] = per_run

    # ---- 判定の指標 ----
    def rep_of(it):
        return reps.get(it["item_id"], {"status": "missing"})

    judge_stats = {}
    for j in ec.JUDGES:
        for v in ec.VERSIONS:
            its = [it for it in items[j] if it["version"] == v and ec.judgeable(it)
                   and not it["meta"].get("integration")]
            rs = [rep_of(it) for it in its]
            done = [x for x in rs if x["status"] != "missing"]
            judge_stats[f"{j}|{v}"] = {
                "items": len(its), "judged": len(done),
                "confirmed": sum(1 for x in done if x["status"] == "confirmed"),
                "hold": sum(1 for x in done if x["status"] == "hold"),
                "all3": sum(1 for x in done if x["all3"]),
                "pairwise_mean": (sum(x["pairwise"] for x in done) / len(done)) if done else None,
                "invalid_votes": sum(x["labels"].count(ec.INVALID) for x in done),
                "evidence_total": sum(x["evidence_total"] for x in done),
                "evidence_ng": sum(x["evidence_ng"] for x in done),
                "labels": dict(Counter(x["label"] for x in done if x["status"] == "confirmed")),
            }
    res["judge_stats"] = judge_stats

    # Q1：条件・様子だけの目標の要素
    q1 = {}
    for r in runs:
        key = f"{r['version']}|{r['run']}"
        els = [it for it in items["J1"] if it["version"] == r["version"] and it["run"] == r["run"]]
        rows = []
        for it in els:
            rr = rep_of(it)
            eid = it["meta"]["element_id"]
            n_assigned = sum(1 for p in r["data"].get("patterns", []) for sp in ec.regular_subproblems(p)
                             if eid in (sp.get("goal_elements") or []))
            n_sp = sum(len(ec.regular_subproblems(p)) for p in r["data"].get("patterns", []))
            rows.append({"id": eid, "content": it["meta"]["content"], "status": rr["status"],
                         "label": rr.get("label"), "labels": rr.get("labels"),
                         "assigned": n_assigned, "n_subproblems": n_sp})
        q1[key] = rows
    res["Q1"] = q1

    # Q2：重なりの記録の正しさ
    q2 = {}
    for v in ec.VERSIONS:
        its = [it for it in items["J2"] if it["version"] == v]
        missing_partner = [it for it in its if not ec.judgeable(it)]
        rs = [rep_of(it) for it in its if ec.judgeable(it)]
        conf = [x for x in rs if x["status"] == "confirmed"]
        q2[v] = {"records": len(its), "partner_missing": len(missing_partner),
                 "judged": len(rs), "confirmed": len(conf),
                 "hold": sum(1 for x in rs if x["status"] == "hold"),
                 "both": sum(1 for x in conf if x["label"] == "both"),
                 "one_side": sum(1 for x in conf if x["label"] == "one_side"),
                 "neither": sum(1 for x in conf if x["label"] == "neither"),
                 "per_run": {}}
        for r in by_v[v]:
            rits = [it for it in its if it["run"] == r["run"] and ec.judgeable(it)]
            rconf = [rep_of(it) for it in rits if rep_of(it)["status"] == "confirmed"]
            q2[v]["per_run"][r["run"]] = {"records": sum(1 for it in its if it["run"] == r["run"]),
                                         "confirmed": len(rconf),
                                         "both": sum(1 for x in rconf if x["label"] == "both")}
    res["Q2"] = q2

    # Q3：多様性
    cls = q3_classify(items["J3"], reps)
    q3: Dict[str, Any] = {}
    for v in ec.VERSIONS:
        rows = {k: x for k, x in cls.items() if k.startswith(v + "|")}
        c = Counter(x["class"] for x in rows.values())
        n_sp_total = sum(len(ec.regular_subproblems(p)) for r in by_v[v] for p in r["data"].get("patterns", []))
        pair_counts: Dict[str, Dict[str, int]] = defaultdict(lambda: {"pairs": 0, "almost_same": 0})
        aux = Counter()
        same_goal = 0
        for it in items["J3"]:
            if it["version"] != v:
                continue
            key = f"{it['meta']['a_pattern']}-{it['meta']['b_pattern']}"
            pair_counts[key]["pairs"] += 1
            rr = rep_of(it)
            if rr["status"] == "confirmed":
                aux[rr["label"]] += 1
                if rr["label"] == "almost_same":
                    pair_counts[key]["almost_same"] += 1
            else:
                aux[rr["status"]] += 1
            same_goal += int(it["meta"]["same_goal_set"])
        q3[v] = {"subproblems": n_sp_total, "with_pairs": len(rows),
                 "no_pairs": n_sp_total - len(rows),
                 "あり": c.get("あり", 0), "なし": c.get("なし", 0), "判定不能": c.get("判定不能", 0),
                 "pattern_pairs": dict(pair_counts), "aux": dict(aux),
                 "pairs": sum(1 for it in items["J3"] if it["version"] == v), "same_goal_pairs": same_goal,
                 "per_run": {}}
        for r in by_v[v]:
            rr_rows = [x for k, x in rows.items() if k.split("|")[1] == r["run"]]
            cc = Counter(x["class"] for x in rr_rows)
            q3[v]["per_run"][r["run"]] = {"あり": cc.get("あり", 0), "なし": cc.get("なし", 0),
                                         "判定不能": cc.get("判定不能", 0)}
    res["Q3"] = q3
    res["Q3_classes"] = cls

    # Q4：元の IR とほぼ同じ部分問題（通常）と，統合課題（参考）
    q4: Dict[str, Any] = {}
    for v in ec.VERSIONS:
        for kind in ("regular", "integration"):
            its = [it for it in items["J4"] if it["version"] == v
                   and bool(it["meta"]["integration"]) == (kind == "integration")]
            if not its:
                continue
            rs = [(it, rep_of(it)) for it in its]
            q4[f"{v}|{kind}"] = {
                "items": len(its),
                "confirmed": sum(1 for _, x in rs if x["status"] == "confirmed"),
                "hold": sum(1 for _, x in rs if x["status"] == "hold"),
                "almost_whole": [{"run": it["run"], "id": it["meta"]["subproblem_id"], "name": it["meta"]["name"]}
                                 for it, x in rs if x.get("label") == "almost_whole"],
                "per_run": {r["run"]: sum(1 for it, x in rs if it["run"] == r["run"] and x.get("label") == "almost_whole")
                            for r in by_v[v]},
                "integration_labels": [{"run": it["run"], "id": it["meta"]["subproblem_id"],
                                        "name": it["meta"]["name"], "status": x["status"],
                                        "label": x.get("label")} for it, x in rs] if kind == "integration" else None,
            }
    res["Q4"] = q4

    # Q8：目標の要素の安定性（引用の集合が同じ要素の出現回数）
    q8 = {}
    for v in ec.VERSIONS:
        counter: Counter = Counter()
        sample_text: Dict[frozenset, str] = {}
        for r in by_v[v]:
            seen = set()
            for el in ec.elements_of(r["data"]):
                key = frozenset(_squash(q) for q in el["quotes"])
                if key in seen:
                    continue
                seen.add(key)
                counter[key] += 1
                sample_text.setdefault(key, el["content"])
        q8[v] = sorted(({"quotes": sorted(k), "example": sample_text[k], "runs": n}
                        for k, n in counter.items()), key=lambda x: (-x["runs"], x["example"]))
    res["Q8"] = q8
    return res


# --------------------------------------------------------------------------- #
# Markdown
# --------------------------------------------------------------------------- #
def to_markdown(res: Dict[str, Any]) -> str:
    L: List[str] = []
    a = L.append
    runs = res["per_run"]

    def rv(v):
        return sorted((k for k in runs if k.startswith(v + "|")), key=lambda k: int(k.split("|")[1][3:]))

    a("# 集計（analysis.py が作る表）")
    a("")
    a("判定（J1〜J4）を使う値は「事前に定めた基準に基づく LLM 評価」（gpt-4.1，温度 0，3 回の多数決）である。")
    a("")
    a("## 試行")
    a("")
    a("| 版 | 試行 | 成否 | API 呼び出し | 応答のモデル | 開始 | 終了 |")
    a("|---|---|---|---|---|---|---|")
    for t in res["trials"]:
        a(f"| {t['version']} | run{t['run']} | {'成功' if t['ok'] else '**失敗**'} | {t['n_api_calls']} | "
          f"{', '.join(t['response_models'])} | {t['started_at']} | {t['finished_at']} |")
    a("")
    a(f"成功した試行：v1 {res['n_ok']['v1']} / v2 {res['n_ok']['v2']}。失敗した試行：{len(res['failed'])}"
      + "".join(f"（{f['version']} {f['run']}）" for f in res["failed"]))
    a("")

    a("## 2.1 第1版と共通の指標")
    a("")
    a("| 指標 | v1 | v2 |")
    a("|---|---|---|")

    def agg(v, f):
        return [f(runs[k]) for k in rv(v)]

    for name, f in [
        ("P1 引用の一致（共通の規則）", lambda x: (x["P1"]["ok"], x["P1"]["total"])),
        ("P1 参考：各版の validation.quotes", lambda x: (x["P1_own"]["ok"] or 0, x["P1_own"]["total"] or 0)),
    ]:
        cells = []
        for v in ec.VERSIONS:
            vals = agg(v, f)
            cells.append(pct(sum(o for o, _ in vals), sum(t for _, t in vals)))
        a(f"| {name} | {cells[0]} | {cells[1]} |")
    cells = [pct(sum(1 for x in agg(v, lambda x: x["P2"]) if x == 3), len(rv(v))) for v in ec.VERSIONS]
    a(f"| P2 パターン数が 3 の実行 | {cells[0]} | {cells[1]} |")
    for label, key in (("P3 部分問題数が 2〜6 のパターン（v2 は通常の部分問題）", "regular"),
                       ("P3 参考：統合課題を含めた数で 2〜6", "all")):
        cells = []
        for v in ec.VERSIONS:
            vals = [n for x in agg(v, lambda x: x["P3"][key]) for n in x.values()]
            cells.append(pct(sum(1 for n in vals if LO <= n <= HI), len(vals)))
        a(f"| {label} | {cells[0]} | {cells[1]} |")
    cells = [pct(sum(1 for x in agg(v, lambda x: x["P4"]) if x), len(rv(v))) for v in ec.VERSIONS]
    a(f"| P4 LLM 出力で ID が重複した実行 | {cells[0]} | {cells[1]} |")
    cells = [pct(sum(len(x["hits"]) for x in agg(v, lambda x: x["P5"])),
                 sum(x["total"] for x in agg(v, lambda x: x["P5"]))) for v in ec.VERSIONS]
    a(f"| P5 constraints に守りたい価値の語（項目） | {cells[0]} | {cells[1]} |")
    cells = []
    for v in ec.VERSIONS:
        covs = [c for x in agg(v, lambda x: x["P6"]) for c in x.values()]
        cells.append(pct(sum(1 for c in covs if not c["unassigned"]), len(covs))
                     + f"、存在しない ID {sum(len(c['unknown']) for c in covs)} 件")
    a(f"| P6 **参考**：すべての目標の要素が割り当てられたパターン | {cells[0]} | {cells[1]} |")
    cells = [", ".join(str(x) for x in agg(v, lambda x: x["n_elements"])) for v in ec.VERSIONS]
    a(f"| 目標の要素の数（実行ごと） | {cells[0]} | {cells[1]} |")
    a("")
    hits = [(k, h) for k in runs for h in runs[k]["P5"]["hits"]]
    if hits:
        a("P5 で該当した項目：")
        a("")
        for k, h in hits:
            a(f"- {k.replace('|', ' ')} {h['where']}：「{h['text']}」（{', '.join(h['words'])}）")
        a("")

    a("## 2.2 第2版の変更点に対応する指標")
    a("")
    a("### Q1 条件・様子だけからなる目標の要素（J1）")
    a("")
    a("| 版 | 実行 | 要素の数 | 条件・様子だけ（確定） | 判定保留 | その要素を割り当てた通常の部分問題 |")
    a("|---|---|---|---|---|---|")
    for v in ec.VERSIONS:
        for k in rv(v):
            rows = res["Q1"][k]
            co = [x for x in rows if x["label"] == "condition_only"]
            a(f"| {v} | {k.split('|')[1]} | {len(rows)} | {len(co)}"
              + ("（" + "、".join(f"{x['id']}「{x['content']}」" for x in co) + "）" if co else "")
              + f" | {sum(1 for x in rows if x['status'] == 'hold')} | "
              + ("、".join(f"{x['id']}: {x['assigned']}/{x['n_subproblems']}" for x in co) or "－") + " |")
    a("")

    a("### Q2 重なりの記録の正しさ（J2）")
    a("")
    a("記録された重なりが正しいか（実際に両方で扱っているか）を測る。記録されなかった重なり（見落とし）は評価の対象外。")
    a("")
    a("| 版 | 記録 | 相手が同じパターンにない | 判定した | 確定 | 両方で扱う（正しい） | 片方だけ | どちらも扱わない | 判定保留 |")
    a("|---|---|---|---|---|---|---|---|---|")
    for v in ec.VERSIONS:
        q = res["Q2"][v]
        a(f"| {v} | {q['records']} | {q['partner_missing']} | {q['judged']} | {q['confirmed']} | "
          f"{pct(q['both'], q['confirmed'])} | {q['one_side']} | {q['neither']} | {q['hold']} |")
    a("")
    for v in ec.VERSIONS:
        a(f"- {v} の実行ごと（正しい／確定）：" + "、".join(
            f"{run} {pct(x['both'], x['confirmed']) if x['records'] else '評価対象なし（記録 0 件）'}"
            for run, x in res["Q2"][v]["per_run"].items()))
    sw = [runs[k]["scope_out_with_ids_v2"] for k in rv("v2")]
    a(f"- v2 の scope_out に ID が付いた件数（実行ごと）：{', '.join(str(x) for x in sw)}")
    a("")

    a("### Q3 パターン間の多様性（J3）")
    a("")
    a("**主な集計：** 部分問題ごとに、別のパターンに almost_same（ほぼ同じ）と確定した相手がいるか。")
    a("")
    a("| 版 | 部分問題（通常） | 組を持つ | 類似相手あり | 類似相手なし | 類似相手がいる割合 | 判定不能 | 組を持たない |")
    a("|---|---|---|---|---|---|---|---|")
    for v in ec.VERSIONS:
        q = res["Q3"][v]
        a(f"| {v} | {q['subproblems']} | {q['with_pairs']} | {q['あり']} | {q['なし']} | "
          f"{pct(q['あり'], q['あり'] + q['なし'])} | {pct(q['判定不能'], q['with_pairs'])} | {q['no_pairs']} |")
    a("")
    for v in ec.VERSIONS:
        a(f"- {v} の実行ごと（あり／なし／判定不能）：" + "、".join(
            f"{run} {x['あり']}/{x['なし']}/{x['判定不能']}" for run, x in res["Q3"][v]["per_run"].items()))
    a("")
    a("パターンの組ごとの almost_same と確定した組の数（5 回の合計）：")
    a("")
    a("| パターンの組 | v1 | v2 |")
    a("|---|---|---|")
    keys = sorted(set(res["Q3"]["v1"]["pattern_pairs"]) | set(res["Q3"]["v2"]["pattern_pairs"]))
    for key in keys:
        cells = []
        for v in ec.VERSIONS:
            x = res["Q3"][v]["pattern_pairs"].get(key)
            cells.append(f"{x['almost_same']}/{x['pairs']}" if x else "－")
        a(f"| {key} | {cells[0]} | {cells[1]} |")
    a("")
    a("**補助の集計：** 全組の 3 段階の割合。")
    a("")
    a("| 版 | 組 | ほぼ同じ | 一部重なる | 異なる | 判定保留 | 未判定 |")
    a("|---|---|---|---|---|---|---|")
    for v in ec.VERSIONS:
        q = res["Q3"][v]
        n = q["pairs"]
        a(f"| {v} | {n} | {pct(q['aux'].get('almost_same', 0), n)} | {pct(q['aux'].get('partial', 0), n)} | "
          f"{pct(q['aux'].get('different', 0), n)} | {q['aux'].get('hold', 0)} | {q['aux'].get('missing', 0)} |")
    a("")
    a("**参考指標（Q3'）：** 目標の要素の割り当て（goal_elements の集合）が同じ組の数。目標の要素の定義が版で違うため参考。")
    a(f"v1 {pct(res['Q3']['v1']['same_goal_pairs'], res['Q3']['v1']['pairs'])}、"
      f"v2 {pct(res['Q3']['v2']['same_goal_pairs'], res['Q3']['v2']['pairs'])}")
    a("")

    a("### Q4 元の IR とほぼ同じ部分問題（J4）")
    a("")
    a("| 版 | 対象 | 項目 | 確定 | ほぼ同じ | 判定保留 | 実行ごとのほぼ同じ |")
    a("|---|---|---|---|---|---|---|")
    for key, q in res["Q4"].items():
        v, kind = key.split("|")
        label = "通常の部分問題" if kind == "regular" else "統合課題（**参考**）"
        a(f"| {v} | {label} | {q['items']} | {q['confirmed']} | {pct(len(q['almost_whole']), q['confirmed'])} | "
          f"{q['hold']} | {', '.join(str(n) for n in q['per_run'].values())} |")
    a("")
    for key, q in res["Q4"].items():
        for x in q["almost_whole"]:
            a(f"- ほぼ同じ：{key.replace('|', ' ')} {x['run']} {x['id']}「{x['name']}」")
    a("")

    a("### Q5 統合課題（第2版）")
    a("")
    a("| 実行 | パターン | ID | 名前 | 調整が必要な部分問題 | contradiction の引用 | 検証の問題 |")
    a("|---|---|---|---|---|---|---|")
    n_int = 0
    for k in rv("v2"):
        for x in runs[k]["Q5"]:
            n_int += 1
            a(f"| {k.split('|')[1]} | {x['pattern_id']} | {x['subproblem_id']} | {x['name']} | "
              f"{', '.join(x['related'])} | {' / '.join('「' + q + '」' for q in x['contradiction_quotes'])} | "
              f"{', '.join(x['problems']) or 'なし'} |")
    a("")
    per_run_int = [len(runs[k]["Q5"]) for k in rv("v2")]
    a(f"統合課題の数（実行ごと）：{', '.join(str(n) for n in per_run_int)}（計 {n_int}）")
    a("")

    a("### Q6 contradiction の引用が原文の文と一致しない件数")
    a("")
    a("| 版 | 一致しない | 引用の数 |")
    a("|---|---|---|")
    for v in ec.VERSIONS:
        ng = sum(len(runs[k]["Q6"]["ng"]) for k in rv(v))
        tot = sum(runs[k]["Q6"]["total"] for k in rv(v))
        a(f"| {v} | {pct(ng, tot)} | {tot} |")
    a("")

    a("### Q7 linked_ir_items の正しさ")
    a("")
    a("第2版は linked_ir_items を同じ規則で導出しているため、構成上ほぼ 100% になる。")
    a("")
    a("| 版 | 引用元の項目と一致した部分問題 |")
    a("|---|---|")
    for v in ec.VERSIONS:
        ok = sum(runs[k]["Q7"]["ok"] for k in rv(v))
        tot = sum(runs[k]["Q7"]["total"] for k in rv(v))
        a(f"| {v} | {pct(ok, tot)} |")
    a("")
    diff = Counter()
    for k in rv("v1"):
        for x in runs[k]["Q7"]["ng"]:
            for it in set(x["linked"]) - set(x["source"]):
                diff[f"linked にあるが引用元にない: {it}"] += 1
            for it in set(x["source"]) - set(x["linked"]):
                diff[f"引用元にあるが linked にない: {it}"] += 1
    if diff:
        a("v1 の不一致の内訳：" + "、".join(f"{k} {n}" for k, n in diff.most_common()))
        a("")

    a("### Q8 目標の要素の取り出しの安定性")
    a("")
    for v in ec.VERSIONS:
        a(f"#### {v}")
        a("")
        a("| 実行 | ID | 内容 | 達成条件 | 引用 |")
        a("|---|---|---|---|---|")
        for k in rv(v):
            for el in runs[k]["elements"]:
                a(f"| {k.split('|')[1]} | {el['id']} | {el['content']} | {' / '.join(el['conditions']) or '－'} | "
                  f"{' / '.join('「' + q + '」' for q in el['quotes'])} |")
        a("")
        a(f"引用の集合が同じ要素の出現回数（{res['n_ok'][v]} 回中）：")
        a("")
        for x in res["Q8"][v]:
            a(f"- {x['runs']} 回：{x['example']}（引用 {' / '.join('「' + q + '」' for q in x['quotes'])}）")
        a("")

    a("## 判定の記録")
    a("")
    a("| 判定 | 版 | 項目 | 判定済み | 確定 | 判定保留 | 3 回とも一致 | 組ごとの一致の平均 | 無効の判定 | 根拠の引用の不一致 |")
    a("|---|---|---|---|---|---|---|---|---|---|")
    for key, s in res["judge_stats"].items():
        j, v = key.split("|")
        pm = f"{s['pairwise_mean']:.3f}" if s["pairwise_mean"] is not None else "－"
        a(f"| {j} | {v} | {s['items']} | {s['judged']} | {s['confirmed']} | {s['hold']} | "
          f"{pct(s['all3'], s['judged'])} | {pm} | {s['invalid_votes']} | {pct(s['evidence_ng'], s['evidence_total'])} |")
    a("")
    a("（J4 の統合課題の項目は、この表に含めていない。）")
    return "\n".join(L) + "\n"


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--runs", default=os.path.join(HERE, "runs"))
    p.add_argument("--judgments", default=os.path.join(HERE, "judgments"))
    p.add_argument("--ir", default=os.path.join(ec.ROOT, "data", "IR_1215.jsonl"))
    p.add_argument("--out", default=HERE)
    args = p.parse_args()
    from ir_loader import load_and_select
    card = load_and_select(args.ir).objective_card
    res = analyze(args.runs, args.judgments, card)
    with open(os.path.join(args.out, "analysis.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2, default=list)
    with open(os.path.join(args.out, "analysis.md"), "w", encoding="utf-8") as f:
        f.write(to_markdown(res))
    print(f"[完了] {os.path.join(args.out, 'analysis.md')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
