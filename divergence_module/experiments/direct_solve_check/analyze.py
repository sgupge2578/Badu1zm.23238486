"""
analyze.py
==========
実験 1（点検の判定の基準の確認）と実験 2（S0・S1 の 5 回の実行）を集計し，results.md に書く。
divergence_module/ から実行する:

    .venv/bin/python experiments/direct_solve_check/analyze.py

期待する印（inspection_cases.json の expected_mark）を直したら，判定をやり直さずにこれだけを再実行すればよい。
"""

import json
import os
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "src"))

import solution_inspector as si  # noqa: E402

MARKS = (si.MARK_OK, si.MARK_UNSURE, si.MARK_NG)


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def analyze_inspection(lines, summary, version):
    spec = _load(os.path.join(HERE, "inspection_cases.json"))
    path = os.path.join(HERE, "inspection_runs", version, "judgments.json")
    if not os.path.exists(path):
        lines.append("（実験 1 の判定の記録がない）\n")
        return
    data = _load(path)
    by_case = defaultdict(list)
    for j in data["judgments"]:
        by_case[j["case_id"]].append(j)
    cases = spec["cases"]
    single = Counter()   # (期待, 1 回ごとの印)
    agg = Counter()      # (期待, まとめた印)
    agg_type = Counter()  # (案の種類, 一致したか)
    stable = 0
    ev_missing = 0
    invalid = 0
    rows = []
    for c in cases:
        js = sorted(by_case.get(c["case_id"], []), key=lambda j: j["n"])
        # 印は保存した答え（q1・q2・evidence）から今のコードで決め直す（引用の照合を直したときのため）
        js = [dict(j, **si.mark_from_answers(j, c["solution_text"])) for j in js]
        marks = [j["mark"] for j in js]
        for m in marks:
            single[(c["expected_mark"], m)] += 1
        ev_missing += sum(1 for j in js if j["mark_before_evidence_check"] != j["mark"])
        invalid += sum(1 for j in js if not j["answer_valid"])
        a = si.aggregate_marks(marks) if marks else "-"
        agg[(c["expected_mark"], a)] += 1
        typ = c["case_id"].split("-")[1][:2]
        agg_type[(typ, a == c["expected_mark"])] += 1
        if len(set(marks)) == 1:
            stable += 1
        q1s = "/".join(str(j["q1"]) for j in js)
        q2s = "/".join(str(j["q2"]) for j in js)
        rows.append((c, marks, a, q1s, q2s, js))
    n = len(cases)
    n_single = sum(single.values())
    match_single = sum(v for (e, m), v in single.items() if e == m)
    match_agg = sum(v for (e, m), v in agg.items() if e == m)
    summary[f"exp1_{version}"] = {"cases": n, "judgments": n_single, "single_match": match_single,
                                  "agg_match": match_agg, "stable": stable}
    lines.append(f"- 案 {n} 件 × {data['n_judgments']} 回 = {n_single} 回の判定（model={data['model']}，"
                 f"応答のモデル {data.get('response_models')}）")
    lines.append(f"- 1 回ごとの印が期待と一致: {match_single} / {n_single}")
    lines.append(f"- 3 回をまとめた印が期待と一致: {match_agg} / {n}")
    lines.append(f"- 3 回とも同じ印だった案: {stable} / {n}")
    lines.append(f"- 引用が案になく × にした判定: {ev_missing} 回。決められた値以外の答え: {invalid} 回")
    lines += ["", "#### 期待する印 × まとめた印（案の件数）", "", "| 期待＼結果 | ○ | △ | × |", "|---|---|---|---|"]
    for e in MARKS:
        lines.append(f"| {e} | " + " | ".join(str(agg[(e, m)]) for m in MARKS) + " |")
    lines += ["", "#### 期待する印 × 1 回ごとの印（判定の回数）", "", "| 期待＼結果 | ○ | △ | × |", "|---|---|---|---|"]
    for e in MARKS:
        lines.append(f"| {e} | " + " | ".join(str(single[(e, m)]) for m in MARKS) + " |")
    lines += ["", "#### 案の種類ごとの一致（まとめた印）", "", "| 種類 | 一致 | 不一致 |", "|---|---|---|"]
    for typ, label in spec["types"].items():
        lines.append(f"| {typ}: {label} | {agg_type[(typ, True)]} | {agg_type[(typ, False)]} |")
    lines += ["", "#### 案ごとの結果", "", "| 案 | 期待 | 3 回の印 | まとめ | q1 | q2 |", "|---|---|---|---|---|---|"]
    for c, marks, a, q1s, q2s, _ in rows:
        flag = "" if a == c["expected_mark"] else " ✗"
        lines.append(f"| {c['case_id']} | {c['expected_mark']} | {''.join(marks)} | {a}{flag} | {q1s} | {q2s} |")
    lines += ["", "#### 期待と違った案の理由（1 回目〜3 回目）", ""]
    for c, marks, a, _, _, js in rows:
        if a == c["expected_mark"]:
            continue
        lines.append(f"- **{c['case_id']}**（期待 {c['expected_mark']}，結果 {a}）: {c['solution_text']}")
        for j in js:
            extra = "" if j["evidence_found"] else "（引用が案にない）"
            lines.append(f"  - {j['n']}: {j['mark']} {j['q1']}/{j['q2']}{extra} {j['reason']}")
    lines.append("")


def recheck(res):
    """保存した答え（q1・q2・evidence）から，今のコードで印・まとめ・最もよい候補・行き先を決め直す。"""
    out = []
    for ins in res["inspections"]:
        marks = {}
        jm = {}
        reasons = Counter()
        for row in ins["items"]:
            js = [si.mark_from_answers(j, ins["solution_text"]) for j in row["judgments"]]
            jm[row["item_id"]] = [j["mark"] for j in js]
            marks[row["item_id"]] = si.aggregate_marks(jm[row["item_id"]])
            for j in js:
                if j["mark"] == si.MARK_NG:
                    reasons["引用が案にない" if j["mark_before_evidence_check"] != si.MARK_NG else str(j["q1"])] += 1
        out.append({"candidate_id": ins["candidate_id"], "marks": marks, "judgment_marks": jm,
                    "counts": si.count_marks(marks), "route": si.route_of(marks),
                    "confidence": si.confidence(marks), "ng_reasons": reasons})
    return out, si.best_candidate(out)


def analyze_runs(lines, summary):
    path = os.path.join(HERE, "runs", "trials.json")
    if not os.path.exists(path):
        lines.append("（実験 2 の実行の記録がない）\n")
        return
    trials = _load(path)
    ok = [t for t in trials if t.get("ok")]
    lines.append(f"- 実行 {len(trials)} 回，成功 {len(ok)} 回")
    lines.append(f"- 元の IR ファイルのハッシュが変わらなかった回: "
                 f"{sum(1 for t in trials if t['ir_sha256_before'] == t['ir_sha256_after'])} / {len(trials)}")
    lines.append("- 「実行時」は実行したときのコードの印。「照合を直した後」は，保存した答えから今のコード"
                 "（引用の照合を直したもの）で決め直した印（LLM は呼び直していない）。")
    lines += ["", "### 回ごとの最もよい候補", "",
              "| 回 | 目標の要素 | 実行時: 候補・印・行き先 | 照合を直した後: 候補・印・確信度・行き先 | API 呼び出し |",
              "|---|---|---|---|---|"]
    item_marks = defaultdict(Counter)
    routes_saved, routes_new = Counter(), Counter()
    ng_reasons_saved, ng_reasons_new = Counter(), Counter()
    detail = []
    for t in trials:
        n = t["run"]
        d = os.path.join(HERE, "runs", f"run{n}")
        if not t.get("ok"):
            lines.append(f"| {n} | 失敗 | | | {t['n_api_calls']} |")
            continue
        res = _load(os.path.join(d, "direct_solve.json"))
        cands, best = recheck(res)
        goals = [it for it in res["items"] if it["kind"] == si.KIND_GOAL]
        goal_txt = "、".join(f"{g['id']} {g['content']}（{' / '.join(g['conditions'])}）" for g in goals)
        saved = " ".join(f"{k}{v}" for k, v in t["best_marks"].items())
        newm = " ".join(f"{k}{v}" for k, v in best["marks"].items())
        lines.append(f"| {n} | {goal_txt} | {t['best_candidate_id']} {saved} {t['route']} | "
                     f"{best['candidate_id']} {newm} {best['confidence']} {best['route']} | {t['n_api_calls']} |")
        routes_saved[t["route"]] += 1
        routes_new[best["route"]] += 1
        for ins in res["inspections"]:
            for row in ins["items"]:
                for j in row["judgments"]:
                    if j["mark"] == si.MARK_NG:
                        ng_reasons_saved["引用が案にない" if j["mark_before_evidence_check"] != si.MARK_NG
                                         else str(j["q1"])] += 1
        for c in cands:
            ng_reasons_new.update(c["ng_reasons"])
            for iid, m in c["marks"].items():
                item_marks[iid][m] += 1
            detail.append((n, c))
    summary["exp2"] = {"trials": len(trials), "ok": len(ok), "routes_at_run": dict(routes_saved),
                       "routes_rechecked": dict(routes_new)}
    lines += ["", f"- 行き先（実行時）: {dict(routes_saved)}。行き先（照合を直した後）: {dict(routes_new)}",
              f"- × の判定の内訳（1 回ごと）: 実行時 {dict(ng_reasons_saved)}，照合を直した後 {dict(ng_reasons_new)}"]
    lines += ["", "### 全候補の項目ごとのまとめた印（照合を直した後。回と候補をまたいだ件数）", "",
              "| 項目 | ○ | △ | × |", "|---|---|---|---|"]
    for iid in sorted(item_marks):
        lines.append(f"| {iid} | " + " | ".join(str(item_marks[iid][m]) for m in MARKS) + " |")
    lines += ["", "### 全候補の印（照合を直した後。3 回の印 → まとめ）", ""]
    for n, c in detail:
        cells = " ".join(f"{iid}:{''.join(c['judgment_marks'][iid])}→{m}" for iid, m in c["marks"].items())
        lines.append(f"- run{n} {c['candidate_id']}: {cells}（{c['route']}）")
    lines.append("")


def main():
    summary = {}
    lines = ["# 直接解く段階（S0・S1）と点検の確認の結果", "",
             "analyze.py が書き出したもの。手で直さない。README.md に考察を書く。", "",
             "## 実験 1: 人が作った案による点検の判定の基準の確認", "",
             "判定の基準の版: v1＝別紙（打ち合わせ資料_1130）の案のまま，v2＝案 A（問い 2 を"
             "「手立てが一般的な知識で妥当と言えるか」にしたもの）。", ""]
    for version in ("v1", "v2"):
        lines += [f"### 判定の基準 {version}", ""]
        analyze_inspection(lines, summary, version)
    lines += ["## 実験 2: IR_1215 で S0・S1 を 5 回", ""]
    analyze_runs(lines, summary)
    with open(os.path.join(HERE, "results.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    with open(os.path.join(HERE, "analysis.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
