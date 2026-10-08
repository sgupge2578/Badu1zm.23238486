"""
cinii_report.py
===============
実験3の結果（cinii_results.json）を表にまとめる。

* 条件・部分問題ごとの、検索式ごとの件数と上位 3 件のタイトル
* 報告用: SP-001 の「部分問題 → 観点 → 検索式 → 件数 → 文献タイトル」（P0、run1）
  検索式がどの観点に対応するかは、観点別の検索語が検索式に含まれるかで判定する。

実行（divergence_module/ から）:
    python experiments/central_concept_check/cinii_report.py
出力: cinii_results.md
"""

from __future__ import annotations

import json
import os
from collections import defaultdict
from typing import List

HERE = os.path.dirname(os.path.abspath(__file__))
LABELS = {"old": "従来の方式（1 語ずつ）", "P0": "P0", "P1": "P1"}


def esc(text: str) -> str:
    """表のセルで「|」が区切りと解釈されないようにする。"""
    return text.replace("|", "\\|")


def main() -> None:
    with open(os.path.join(HERE, "cinii_results.json"), encoding="utf-8") as f:
        results = json.load(f)

    lines: List[str] = ["# CiNii で取得できる文献（実験3）", "",
                        "- 各条件の run1（SP-001 は DP-001_run1、SP-003 は DP-002_run1）の、対象が「文献」の検索式",
                        "- パラメータ: lang=ja、sortorder=4（関連度順）、count=3", ""]

    # 1. 集計
    lines += ["## 1. 条件ごとの集計", "",
              "| 部分問題 | 条件 | 送った検索式 | 1 件以上 | 0 件 | 件数の合計 |", "|---|---|---|---|---|---|"]
    groups = defaultdict(list)
    for r in results:
        groups[(r["subproblem_id"], r["condition"])].append(r)
    for (sid, cond) in sorted(groups, key=lambda x: (x[0], list(LABELS).index(x[1]))):
        rs = groups[(sid, cond)]
        lines.append(f"| {sid} | {LABELS[cond]} | {len(rs)} | {sum(1 for r in rs if r['total'] > 0)} "
                     f"| {sum(1 for r in rs if r['total'] == 0)} | {sum(r['total'] for r in rs)} |")
    lines.append("")

    # 2. 検索式ごとの件数と上位 3 件
    lines += ["## 2. 検索式ごとの件数と上位 3 件", "",
              "| 部分問題 | 条件 | 言語 | 検索式 | 件数 | 上位 3 件のタイトル |", "|---|---|---|---|---|---|"]
    for (sid, cond) in sorted(groups, key=lambda x: (x[0], list(LABELS).index(x[1]))):
        for r in groups[(sid, cond)]:
            titles = " / ".join(esc(t) for t in r["top3"]) or "－"
            lines.append(f"| {sid} | {LABELS[cond]} | {r['lang']} | `{esc(r['query'])}` | {r['total']} | {titles} |")
    lines.append("")

    # 3. 報告用: SP-001 の流れ（P0、run1）
    with open(os.path.join(HERE, "runs", "P0", "DP-001_run1.json"), encoding="utf-8") as f:
        plan = json.load(f)
    k = next(x for x in plan["subproblem_keywords"] if x["subproblem_id"] == "SP-001")
    with open(os.path.join(HERE, "..", "..", "data", "decompositions",
                           "IR_1215_decomposition_1005.json"), encoding="utf-8") as f:
        decomposition = json.load(f)
    sp = next(s for p in decomposition["patterns"] for s in p["subproblems"]
              if s["subproblem_id"] == "SP-001")
    lines += ["## 3. 報告用: SP-001 の部分問題 → 観点 → 検索式 → 件数 → 文献タイトル（P0、run1）", "",
              f"- 部分問題: **SP-001 {sp['name']}** — {sp['description']}",
              f"- 観点（{len(k['facets'])} 件）: " + "、".join(f["facet"] for f in k["facets"]), "",
              "| 部分問題 | 観点（検索式に語が含まれる観点） | 検索式（文献） | 言語 | 件数 | 上位 3 件のタイトル |",
              "|---|---|---|---|---|---|"]
    for r in groups[("SP-001", "P0")]:
        facets = [f["facet"] for f in k["facets"]
                  if any(t and t in r["query"] for t in f["ja"] + f["en"])]
        titles = "<br>".join(esc(t) for t in r["top3"]) or "（0 件）"
        lines.append(f"| SP-001 {sp['name']} | {'、'.join(facets) or '－'} | `{esc(r['query'])}` "
                     f"| {r['lang']} | {r['total']} | {titles} |")
    lines.append("")

    text = "\n".join(lines)
    with open(os.path.join(HERE, "cinii_results.md"), "w", encoding="utf-8") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()
