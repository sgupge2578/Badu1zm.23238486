"""
analyze.py
==========
部分問題ごとの検索語の「はみ出し」と「安定性」を集計する（作業1の検証）。

入力:
    runs/<パターンID>_run<n>.json : main.py --stop-after keywords の keyword_plan.json
    annotations.csv               : (部分問題, 検索語) ごとの判定（人手）
        category: A=範囲内 / B=同じパターン内の他の部分問題寄り /
                  C=他のパターンの観点寄り / D=どの部分問題にも当たらない（IR由来・汎用）
出力:
    results.md（標準出力にも表示）

実行（divergence_module/ から）:
    python experiments/keyword_scope_check/analyze.py

語の一致は完全一致で判定する（「家事時間」と「家事時間管理」は別の語として数える）。
"""

from __future__ import annotations

import csv
import glob
import itertools
import json
import os
import sys
from collections import Counter, defaultdict
from typing import Dict, List, Set, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
CATEGORIES = ["A", "B", "C", "D"]
LANGS = ["ja", "en"]

# (pattern_id, subproblem_id) をキーにする
SPKey = Tuple[str, str]


def load_runs() -> Tuple[Dict[SPKey, str], Dict[SPKey, Dict[str, List[Set[str]]]]]:
    """各実行の検索語を読み込む。返り値は (部分問題名, 部分問題→言語→実行ごとの語集合)。"""
    names: Dict[SPKey, str] = {}
    runs: Dict[SPKey, Dict[str, List[Set[str]]]] = defaultdict(lambda: defaultdict(list))
    paths = sorted(glob.glob(os.path.join(HERE, "runs", "*.json")))
    if not paths:
        sys.exit("[エラー] runs/*.json がありません。")
    for path in paths:
        with open(path, encoding="utf-8") as f:
            plan = json.load(f)
        for k in plan["subproblem_keywords"]:
            key = (k["pattern_id"], k["subproblem_id"])
            names[key] = k["subproblem_name"]
            for lang in LANGS:
                runs[key][lang].append(set(k[lang]))
    return names, runs


def load_annotations() -> Dict[Tuple[str, str, str, str], Dict[str, str]]:
    """判定 CSV を (pattern_id, subproblem_id, lang, term) → 行 の辞書で返す。"""
    result = {}
    with open(os.path.join(HERE, "annotations.csv"), encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if row["category"] not in CATEGORIES:
                sys.exit(f"[エラー] 不明な category: {row}")
            key = (row["pattern_id"], row["subproblem_id"], row["lang"], row["term"])
            result[key] = row
    return result


def jaccard(a: Set[str], b: Set[str]) -> float:
    """2 集合の Jaccard 係数（両方空なら 1.0）。"""
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def pct(n: int, d: int) -> str:
    """割合を「n（xx%）」の形で返す。"""
    return f"{n}（{n / d * 100:.0f}%）" if d else "0"


def main() -> None:
    names, runs = load_runs()
    ann = load_annotations()

    # 判定漏れがあれば止める（集計結果に未判定の語が混ざらないように）
    missing = []
    for (pid, sid), langs in runs.items():
        for lang, sets in langs.items():
            for term in set().union(*sets):
                if (pid, sid, lang, term) not in ann:
                    missing.append(f"{pid},{sid},{lang},{term}")
    if missing:
        sys.exit("[エラー] 判定が無い語があります:\n" + "\n".join(missing))

    lines: List[str] = []
    n_runs = len(next(iter(runs.values()))["ja"])
    lines.append("# 部分問題ごとの検索語：はみ出しと安定性の集計")
    lines.append("")
    lines.append(f"- 実行回数: 各パターン {n_runs} 回 / 部分問題数: {len(runs)}")
    lines.append("- 語の一致は完全一致。延べ = 全実行での出現回数の合計、異なり = 重複を除いた語数")
    lines.append("")

    # 1. はみ出しの集計（延べ）
    lines.append("## 1. はみ出しの集計（延べ出現回数、ja+en）")
    lines.append("")
    lines.append("| 部分問題 | 延べ語数 | A 範囲内 | B 同パターン他SP寄り | C 他パターン寄り "
                 "| D どこにも当たらない | はみ出し計（B+C+D） |")
    lines.append("|---|---|---|---|---|---|---|")
    total = Counter()
    out_terms: Dict[SPKey, List[Tuple[str, str, str, int, str]]] = defaultdict(list)
    for key in sorted(runs):
        pid, sid = key
        c = Counter()
        for lang in LANGS:
            freq = Counter(t for s in runs[key][lang] for t in s)
            for term, n in freq.items():
                row = ann[(pid, sid, lang, term)]
                c[row["category"]] += n
                if row["category"] != "A":
                    out_terms[key].append(
                        (row["category"], lang, term, n, row["related_subproblem"]))
        n_all = sum(c.values())
        out = c["B"] + c["C"] + c["D"]
        total.update(c)
        lines.append(
            f"| {pid}/{sid} {names[key]} | {n_all} | {pct(c['A'], n_all)} | {pct(c['B'], n_all)} "
            f"| {pct(c['C'], n_all)} | {pct(c['D'], n_all)} | {pct(out, n_all)} |")
    n_all = sum(total.values())
    out = total["B"] + total["C"] + total["D"]
    lines.append(
        f"| **合計** | {n_all} | {pct(total['A'], n_all)} | {pct(total['B'], n_all)} "
        f"| {pct(total['C'], n_all)} | {pct(total['D'], n_all)} | {pct(out, n_all)} |")
    lines.append("")

    # 2. はみ出した語の一覧
    lines.append("## 2. はみ出した語（出現回数 / 実行回数）")
    lines.append("")
    lines.append("| 部分問題 | 区分 | 語 | 回数 | 寄っている部分問題 |")
    lines.append("|---|---|---|---|---|")
    for key in sorted(out_terms):
        for cat, lang, term, n, rel in sorted(out_terms[key], key=lambda x: (x[0], -x[3])):
            lines.append(f"| {key[1]} | {cat} | {term}（{lang}） | {n}/{n_runs} | {rel or '－'} |")
    lines.append("")

    # 3. 安定性
    lines.append("## 3. 安定性（同じ部分問題から同じ語が出るか）")
    lines.append("")
    lines.append("| 部分問題 | 言語 | 1回あたり語数 | 異なり語数 | 全回出現 | 過半数（3回以上）出現 "
                 "| 1回だけ出現 | 実行間 Jaccard 平均 |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for key in sorted(runs):
        for lang in LANGS:
            sets = runs[key][lang]
            freq = Counter(t for s in sets for t in s)
            pairs = list(itertools.combinations(sets, 2))
            jac = sum(jaccard(a, b) for a, b in pairs) / len(pairs) if pairs else 1.0
            per_run = sum(len(s) for s in sets) / len(sets)
            lines.append(
                f"| {key[1]} {names[key]} | {lang} | {per_run:.1f} | {len(freq)} "
                f"| {sum(1 for n in freq.values() if n == len(sets))} "
                f"| {sum(1 for n in freq.values() if n * 2 > len(sets))} "
                f"| {sum(1 for n in freq.values() if n == 1)} | {jac:.2f} |")
    lines.append("")

    text = "\n".join(lines)
    with open(os.path.join(HERE, "results.md"), "w", encoding="utf-8") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()
