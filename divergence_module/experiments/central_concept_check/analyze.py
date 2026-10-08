"""
analyze.py
==========
実験2: プロンプト条件 P0 / P1 / P2 の比較を集計する。

入力:
    runs/<条件>/<パターンID>_run<n>.json : keyword_plan.json の複製
    ../faceted_keywords/runs/gpt-5.5/   : 参考（base 条件。name なし、3 回）
    central_concepts.json               : 中心概念と判定用の正規表現（事前登録）
    annotations.csv                     : はみ出しの判定（build_annotations.py で生成）
    interpretations.csv                 : P1・P2 の中心概念の解釈が IR と合っているか（人手）
出力:
    results.md（標準出力にも表示）

実行（divergence_module/ から）:
    python experiments/central_concept_check/analyze.py
"""

from __future__ import annotations

import csv
import glob
import json
import os
import re
import sys
from collections import Counter, defaultdict
from typing import Dict, List

HERE = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.join(HERE, "..", "faceted_keywords", "runs", "gpt-5.5")
CONDITIONS = ["base", "P0", "P1", "P2"]
LANGS = ["ja", "en"]


def load(cond: str) -> Dict[str, List[dict]]:
    """条件ごとに、部分問題 ID → 実行ごとの SubProblemKeywords（dict）のリストを返す。"""
    root = BASE_DIR if cond == "base" else os.path.join(HERE, "runs", cond)
    out: Dict[str, List[dict]] = defaultdict(list)
    for path in sorted(glob.glob(os.path.join(root, "*.json"))):
        with open(path, encoding="utf-8") as f:
            plan = json.load(f)
        for k in plan["subproblem_keywords"]:
            k["_run"] = os.path.basename(path).replace(".json", "")
            out[k["subproblem_id"]].append(k)
    return out


def terms(k: dict, lang: str) -> List[str]:
    """観点別の検索語（重複なし）。"""
    seen: List[str] = []
    for f in k["facets"]:
        for t in f[lang]:
            if t not in seen:
                seen.append(t)
    return seen


def main() -> None:
    with open(os.path.join(HERE, "central_concepts.json"), encoding="utf-8") as f:
        concepts = json.load(f)
    data = {c: load(c) for c in CONDITIONS}
    sids = sorted(data["P0"])

    ann: Dict[tuple, str] = {}
    for path in [os.path.join(HERE, "..", "faceted_keywords", "annotations.csv"),
                 os.path.join(HERE, "annotations.csv")]:
        with open(path, encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                ann[(row["subproblem_id"], row["lang"], row["term"])] = row["category"]

    lines = ["# プロンプト条件の比較（実験2）", "",
             "- base は参考（`../faceted_keywords/` の gpt-5.5、name なし、各 3 回）。P0〜P2 は各 5 回",
             "- 中心概念の判定は central_concepts.json の正規表現（言い換えを含む。事前登録）", ""]

    # 1. 中心概念の出現
    lines += ["## 1. 中心概念が含まれた実行の割合", "",
              "観点 = 観点名または観点内の語、検索語 = 観点別の検索語、検索式 = 検索式のいずれか。"
              "「語の割合」は検索語（延べ）のうち中心概念に当たる語の割合。", "",
              "| 部分問題 | 条件 | 観点 | 検索語 | 検索式 | 中心概念を含む観点数（平均） | 語の割合 |",
              "|---|---|---|---|---|---|---|"]
    summary = defaultdict(list)
    for sid in sids:
        rx = re.compile(concepts[sid]["pattern"], re.IGNORECASE)
        for c in CONDITIONS:
            ks = data[c][sid]
            n = len(ks)
            in_facet = sum(any(rx.search(f["facet"]) or any(rx.search(t) for t in f["ja"] + f["en"])
                               for f in k["facets"]) for k in ks)
            in_terms = sum(any(rx.search(t) for t in terms(k, "ja") + terms(k, "en")) for k in ks)
            in_query = sum(any(rx.search(q["query"]) for q in k["queries"]) for k in ks)
            n_facets = sum(sum(1 for f in k["facets"]
                               if rx.search(f["facet"]) or any(rx.search(t) for t in f["ja"] + f["en"]))
                           for k in ks) / n
            all_terms = [t for k in ks for t in terms(k, "ja") + terms(k, "en")]
            ratio = sum(1 for t in all_terms if rx.search(t)) / len(all_terms)
            summary[c].append(in_terms / n)
            if sid == "SP-003":
                summary[c + "_sp003"] = in_terms / n
            lines.append(f"| {sid} | {c} | {in_facet}/{n} | {in_terms}/{n} | {in_query}/{n} "
                         f"| {n_facets:.1f} | {ratio * 100:.0f}% |")
    lines += ["", "| 条件 | 検索語に中心概念が含まれた割合（6 部分問題の平均） | SP-003 |", "|---|---|---|"]
    for c in CONDITIONS:
        lines.append(f"| {c} | {sum(summary[c]) / len(summary[c]) * 100:.0f}% "
                     f"| {summary[c + '_sp003'] * 100:.0f}% |")
    lines.append("")

    # 2. 観点数と語数
    lines += ["## 2. 観点数と語数（1 実行あたりの平均）", "",
              "| 部分問題 | 条件 | 観点数 | 観点あたり語数（ja） | 検索語 計（ja+en） | 検索式 |",
              "|---|---|---|---|---|---|"]
    for sid in sids:
        for c in CONDITIONS:
            ks = data[c][sid]
            n = len(ks)
            fj = [len(f["ja"]) for k in ks for f in k["facets"]]
            total = sum(len(terms(k, "ja")) + len(terms(k, "en")) for k in ks) / n
            lines.append(f"| {sid} | {c} | {sum(len(k['facets']) for k in ks) / n:.1f} "
                         f"| {sum(fj) / len(fj):.1f} | {total:.1f} "
                         f"| {sum(len(k['queries']) for k in ks) / n:.1f} |")
    lines.append("")

    # 3. はみ出し
    lines += ["## 3. はみ出しの割合（延べ。判定基準は ../faceted_keywords/README.md と同じ）", "",
              "| 部分問題 | " + " | ".join(f"{c}（B/C/D）" for c in CONDITIONS) + " |",
              "|---|" + "---|" * len(CONDITIONS)]
    missing = set()
    totals = {c: Counter() for c in CONDITIONS}
    for sid in sids:
        cells = []
        for c in CONDITIONS:
            cnt = Counter()
            for k in data[c][sid]:
                for lang in LANGS:
                    for t in terms(k, lang):
                        cat = ann.get((sid, lang, t))
                        if cat is None:
                            missing.add((k["pattern_id"], sid, lang, t))
                        else:
                            cnt[cat] += 1
            totals[c].update(cnt)
            n = sum(cnt.values()) or 1
            cells.append(f"{(cnt['B'] + cnt['C'] + cnt['D']) / n * 100:.0f}%"
                         f"（{cnt['B'] / n * 100:.0f}/{cnt['C'] / n * 100:.0f}/{cnt['D'] / n * 100:.0f}）")
        lines.append(f"| {sid} | " + " | ".join(cells) + " |")
    cells = []
    for c in CONDITIONS:
        cnt = totals[c]
        n = sum(cnt.values()) or 1
        cells.append(f"**{(cnt['B'] + cnt['C'] + cnt['D']) / n * 100:.0f}%**"
                     f"（{cnt['B'] / n * 100:.0f}/{cnt['C'] / n * 100:.0f}/{cnt['D'] / n * 100:.0f}、延べ {n}）")
    lines.append("| 合計 | " + " | ".join(cells) + " |")
    lines.append("")
    if missing:
        with open(os.path.join(HERE, "unjudged_terms.csv"), "w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows(sorted(missing))
        sys.exit(f"[エラー] 判定が無い語が {len(missing)} 件あります（unjudged_terms.csv）。")

    # 4. 中心概念の解釈（人手の判定）
    path = os.path.join(HERE, "interpretations.csv")
    if os.path.exists(path):
        with open(path, encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        lines += ["## 4. LLM が示した中心概念の解釈は IR と合っているか（人手）", "",
                  "| 部分問題 | 条件 | 合っている | 一部合っている | 合っていない |", "|---|---|---|---|---|"]
        for sid in sids:
            for c in ["P1", "P2"]:
                v = Counter(r["verdict"] for r in rows if r["subproblem_id"] == sid and r["condition"] == c)
                lines.append(f"| {sid} | {c} | {v['合っている']} | {v['一部合っている']} | {v['合っていない']} |")
        lines.append("")

    text = "\n".join(lines)
    with open(os.path.join(HERE, "results.md"), "w", encoding="utf-8") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()
