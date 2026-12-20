"""
analyze.py
==========
改訂案（2026-12-07）の確認の集計。results.md と analysis.json に書く。divergence_module/ から実行する:

    .venv/bin/python experiments/raw_solve_check/analyze.py

    1. O1・X1 の判定の確認（inspection_runs/v3/judgments.json）: 案ごとに 3 回の印をまとめ，期待した印と比べる。
    2. 流れの 5 回の実行（runs/run<N>/flow.json）: 段階ごとの最もよい候補・印・行き先。
"""

import json
import os
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "src"))

import solution_inspector as si  # noqa: E402


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def marks_str(marks):
    return " ".join(f"{k}{v}" for k, v in (marks or {}).items())


def inspection_check(lines, summary):
    path = os.path.join(HERE, "inspection_runs", "v3", "judgments.json")
    if not os.path.exists(path):
        lines.append("（判定の確認の記録がない）\n")
        return
    spec = _load(os.path.join(HERE, "inspection_cases.json"))
    data = _load(path)
    by_case = defaultdict(list)
    for j in data["judgments"]:
        by_case[j["case_id"]].append(j)
    lines += ["## 1. O1・X1 の判定の確認", "",
              f"モデル {data['model']}，判定の基準 {data['criteria_version']}，各案 3 回。",
              "案と期待する印は Claude Code の下書き（人の確認の前）。", "",
              "| 案 | 期待 | 3 回の印 | まとめ | 一致 | 理由（期待と違った回） |", "|---|---|---|---|---|---|"]
    hits = defaultdict(lambda: [0, 0])
    for case in spec["cases"]:
        js = sorted(by_case.get(case["case_id"], []), key=lambda j: j["n"])
        ms = [j["mark"] for j in js]
        agg = si.aggregate_marks(ms) if ms else ""
        ok = agg == case["expected_mark"]
        key = case["item_id"] + ("（後で足した案）" if case.get("added_after_first_run") else "")
        hits[key][0] += ok
        hits[key][1] += 1
        diff = "／".join(j["reason"].replace("|", "｜") for j in js if j["mark"] != case["expected_mark"])
        lines.append(f"| {case['case_id']} | {case['expected_mark']} | {''.join(ms)} | {agg} | "
                     f"{'○' if ok else '×'} | {diff} |")
        summary.setdefault("inspection", {})[case["case_id"]] = {
            "expected": case["expected_mark"], "marks": ms, "aggregated": agg, "match": ok}
    lines += ["", "| 項目 | 期待と一致した案 |", "|---|---|"]
    for k, (a, n) in hits.items():
        lines.append(f"| {k} | {a} / {n} |")
    lines.append("")


def flow_runs(lines, summary):
    base = os.path.join(HERE, "runs")
    if not os.path.isdir(base):
        lines.append("（流れの実行の記録がない）\n")
        return
    lines += ["## 2. 改訂案の流れの 5 回の実行（IR_1215）", "",
              "| 回 | S1 の最もよい候補の印 | S1 の行き先 | S2（検索した項目・文献・選んだ候補） | S2 の後の印 | S3（目標の要素） | 最後の行き先 |",
              "|---|---|---|---|---|---|---|"]
    for r in sorted(d for d in os.listdir(base) if d.startswith("run")):
        path = os.path.join(base, r, "flow.json")
        if not os.path.exists(path):
            continue
        fl = _load(path)
        steps = {st["step"]: st for st in fl.get("steps", [])}
        s1, s2, s3 = steps.get("S1", {}), steps.get("S2"), steps.get("S3")
        s2_cell = (f"{','.join(s2['targets'])}・{s2['n_sources']} 件・{s2.get('best_candidate_id')}（{s2.get('best_from')}）"
                   if s2 else "－")
        s3_cell = f"{s3['n_goal_elements']} 件（{','.join(s3['goal_element_ids'])}）" if s3 else "－"
        lines.append(f"| {r} | {marks_str(s1.get('best_marks'))} | {s1.get('route')} | {s2_cell} | "
                     f"{marks_str(s2.get('best_marks')) if s2 else '－'} | {s3_cell} | "
                     f"{fl.get('route', 'エラー: ' + str(fl.get('error')))} |")
        summary.setdefault("runs", {})[r] = {"steps": fl.get("steps"), "route": fl.get("route"),
                                             "error": fl.get("error")}
    lines.append("")
    trials = os.path.join(base, "trials.json")
    if os.path.exists(trials):
        lines += ["| 回 | API の呼び出し | 元の IR ファイルが変わっていない |", "|---|---|---|"]
        for t in _load(trials):
            lines.append(f"| run{t['run']} | {t['n_api_calls']} | "
                         f"{'○' if t['ir_sha256_before'] == t['ir_sha256_after'] else '×'} |")
        lines.append("")


def main():
    lines = ["# 改訂案の確認の結果", "", "analyze.py が書き出したもの。手で直さない。考察は README.md。", ""]
    summary = {}
    inspection_check(lines, summary)
    flow_runs(lines, summary)
    with open(os.path.join(HERE, "results.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    with open(os.path.join(HERE, "analysis.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
