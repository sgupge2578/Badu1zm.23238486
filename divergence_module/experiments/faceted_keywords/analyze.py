"""
analyze.py
==========
観点（facet）別の検索語生成を，モデル 2 条件で比較する（2026-10-05）。

入力:
    runs/<モデル>/<パターンID>_run<n>.json : main.py --stop-after keywords の keyword_plan.json
    annotations.csv : (部分問題, 言語, 検索語) ごとの判定（人手。モデル間で共通）
    ../keyword_scope_check/ : 前回の方式（IR 要約＋変換例あり、gpt-4o-mini）の結果

出力:
    results.md（標準出力にも表示）

実行（divergence_module/ から）:
    python experiments/faceted_keywords/analyze.py

判定の対象は観点別の検索語（facets の ja / en）だけ。関連語は検索語ではないため判定しない。
語の一致は完全一致。
"""

from __future__ import annotations

import csv
import glob
import json
import os
import re
import sys
from collections import Counter, defaultdict
from typing import Dict, List, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
PREV = os.path.join(HERE, "..", "keyword_scope_check")
CATEGORIES = ["A", "B", "C", "D"]
LANGS = ["ja", "en"]

# 部分問題の中心概念（name の主要部）と，それに当たる語を見つけるための正規表現。
# 「出たか」の判定は，観点名・観点別の検索語・関連語・検索式のどこかに一致したかで行う。
CENTRAL = {
    "SP-001": ("夕方の時間配分・時間管理",
               r"時間管理|時間配分|時間の配分|時間使用|生活時間|time management|time allocation|time use|time budget"),
    "SP-002": ("調理時間の短縮",
               r"時短|調理時間|料理時間|cooking time|time-saving|quick (meal|recipe|cooking)"),
    "SP-003": ("手作りの納得感",
               r"納得|満足|充足|こだわり|達成感|自己効力|手作り感|satisf|fulfil|sense of accomplishment|self-efficacy"),
    "SP-004": ("外食・総菜利用の心理的障壁",
               r"心理的(障壁|抵抗)|抵抗感|罪悪感|後ろめたさ|psychological barrier|resistance|guilt"),
    "SP-005": ("家事による心理的ストレス",
               r"ストレス|心理的負担|stress|psychological burden"),
    "SP-006": ("子どもとの情緒的な関わり",
               r"情緒的|情動的|愛着|emotional|affective|attachment"),
}


def load_runs(root: str) -> Dict[str, List[dict]]:
    """root/*.json（または root/<model>/*.json）を読み，部分問題 ID → 実行ごとの dict のリストを返す。"""
    result: Dict[str, List[dict]] = defaultdict(list)
    for path in sorted(glob.glob(os.path.join(root, "*.json"))):
        with open(path, encoding="utf-8") as f:
            plan = json.load(f)
        for k in plan["subproblem_keywords"]:
            result[k["subproblem_id"]].append(k)
    return result


def facet_terms(k: dict, lang: str) -> List[str]:
    """部分問題 1 件分の検索語（観点別の語を重複なしで）を返す。前回の方式は ja / en を使う。"""
    if k.get("facets"):
        terms: List[str] = []
        for f in k["facets"]:
            for t in f[lang]:
                if t not in terms:
                    terms.append(t)
        return terms
    return list(k[lang])


def load_annotations(path: str) -> Dict[Tuple[str, str, str], str]:
    """判定 CSV を (subproblem_id, lang, term) → category の辞書で返す。"""
    result = {}
    with open(path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if row["category"] not in CATEGORIES:
                sys.exit(f"[エラー] 不明な category: {row}")
            result[(row["subproblem_id"], row["lang"], row["term"])] = row["category"]
    return result


def scope_counts(runs: Dict[str, List[dict]], ann) -> Tuple[Dict[str, Counter], List[str]]:
    """部分問題ごとの A〜D の延べ件数と，判定が無い語の一覧を返す。"""
    counts: Dict[str, Counter] = {}
    missing: List[str] = []
    for sid, ks in runs.items():
        c = Counter()
        for k in ks:
            for lang in LANGS:
                for t in facet_terms(k, lang):
                    cat = ann.get((sid, lang, t))
                    if cat is None:
                        missing.append(f"{k['pattern_id']},{sid},{lang},{t}")
                    else:
                        c[cat] += 1
        counts[sid] = c
    return counts, sorted(set(missing))


def pct(n: int, d: int) -> str:
    return f"{n / d * 100:.0f}%" if d else "－"


def main() -> None:
    models = sorted(os.path.basename(p) for p in glob.glob(os.path.join(HERE, "runs", "*")))
    runs = {m: load_runs(os.path.join(HERE, "runs", m)) for m in models}
    ann = load_annotations(os.path.join(HERE, "annotations.csv"))

    # 前回の方式（判定は前回の annotations.csv。パターン ID を除いたキーにそろえる）
    prev_runs = load_runs(os.path.join(PREV, "runs"))
    prev_ann = {(sid, lang, term): cat
                for (pid, sid, lang, term), cat in _load_prev_annotations().items()}

    missing_all: List[str] = []
    scopes = {}
    for m in models:
        scopes[m], missing = scope_counts(runs[m], ann)
        missing_all += missing
    if missing_all:
        sys.exit("[エラー] 判定が無い語があります:\n" + "\n".join(sorted(set(missing_all))))
    scopes["前回の方式"], _ = scope_counts(prev_runs, prev_ann)

    sids = sorted(runs[models[0]])
    lines: List[str] = []
    lines.append("# 観点別の検索語生成：モデル比較の集計")
    lines.append("")
    n_runs = {m: len(runs[m][sids[0]]) for m in models}
    lines.append("- 実行回数: " + " / ".join(f"{m} 各 {n} 回" for m, n in n_runs.items())
                 + f" / 前回の方式 各 {len(prev_runs[sids[0]])} 回")
    lines.append("- 判定の対象は観点別の検索語（ja+en）。関連語は対象外。語の一致は完全一致")
    lines.append("")

    # 1. 観点の数と語数
    lines.append("## 1. 観点の数と観点ごとの語数（実行の平均）")
    lines.append("")
    lines.append("| 部分問題 | モデル | 観点数 | 観点あたり語数 ja | 観点あたり語数 en "
                 "| 検索語 計（ja+en） | 検索式 | うち 文献/特許 | 関連語 |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for sid in sids:
        for m in models:
            ks = runs[m][sid]
            n = len(ks)
            nf = sum(len(k["facets"]) for k in ks) / n
            fj = [len(f["ja"]) for k in ks for f in k["facets"]]
            fe = [len(f["en"]) for k in ks for f in k["facets"]]
            total = sum(len(facet_terms(k, "ja")) + len(facet_terms(k, "en")) for k in ks) / n
            nq = sum(len(k["queries"]) for k in ks) / n
            targets = Counter(q["target"] for k in ks for q in k["queries"])
            nrel = sum(len(k["related_terms"].get("ja", [])) + len(k["related_terms"].get("en", []))
                       for k in ks) / n
            lines.append(
                f"| {sid} {ks[0]['subproblem_name']} | {m} | {nf:.1f} "
                f"| {sum(fj) / len(fj):.1f}（{min(fj)}〜{max(fj)}） "
                f"| {sum(fe) / len(fe):.1f}（{min(fe)}〜{max(fe)}） | {total:.1f} | {nq:.1f} "
                f"| {targets.get('文献', 0) / n:.1f} / {targets.get('特許', 0) / n:.1f} | {nrel:.1f} |")
    lines.append("")

    # 2. はみ出し
    lines.append("## 2. 部分問題の範囲を越えた語の割合（延べ）")
    lines.append("")
    conds = models + ["前回の方式"]
    lines.append("| 部分問題 | " + " | ".join(f"{c} はみ出し（B/C/D）" for c in conds) + " |")
    lines.append("|---|" + "---|" * len(conds))
    totals = {c: Counter() for c in conds}
    for sid in sids:
        cells = []
        for c in conds:
            s = scopes[c][sid]
            totals[c].update(s)
            n = sum(s.values())
            cells.append(f"{pct(s['B'] + s['C'] + s['D'], n)}"
                         f"（{pct(s['B'], n)}/{pct(s['C'], n)}/{pct(s['D'], n)}）")
        lines.append(f"| {sid} | " + " | ".join(cells) + " |")
    cells = []
    for c in conds:
        s = totals[c]
        n = sum(s.values())
        cells.append(f"**{pct(s['B'] + s['C'] + s['D'], n)}**"
                     f"（{pct(s['B'], n)}/{pct(s['C'], n)}/{pct(s['D'], n)}、延べ {n} 語）")
    lines.append("| 合計 | " + " | ".join(cells) + " |")
    lines.append("")

    # 3. 中心概念
    lines.append("## 3. 部分問題の中心概念が出たか（出た実行数 / 実行数）")
    lines.append("")
    lines.append("一致の基準は analyze.py の CENTRAL（正規表現）。")
    lines.append("")
    lines.append("| 部分問題 | 中心概念 | モデル | 観点名 | 検索語 | 関連語 | 検索式 | 一致した語の例 |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for sid in sids:
        label, pattern = CENTRAL[sid]
        rx = re.compile(pattern, re.IGNORECASE)
        for m in conds:
            ks = runs[m][sid] if m in runs else prev_runs[sid]
            hit = Counter()
            examples: List[str] = []
            for k in ks:
                places = {
                    "観点名": [f["facet"] for f in k.get("facets", [])],
                    "検索語": facet_terms(k, "ja") + facet_terms(k, "en"),
                    "関連語": k.get("related_terms", {}).get("ja", [])
                              + k.get("related_terms", {}).get("en", []),
                    "検索式": [q["query"] for q in k.get("queries", [])],
                }
                for place, texts in places.items():
                    matched = [t for t in texts if rx.search(t)]
                    if matched:
                        hit[place] += 1
                        if place == "検索語":
                            examples += [t for t in matched if t not in examples]
            n = len(ks)
            # 前回の方式には観点名・関連語・検索式が無いため「－」にする
            cell = {p: ("－" if m == "前回の方式" and p != "検索語" else "%d/%d" % (hit[p], n))
                    for p in ("観点名", "検索語", "関連語", "検索式")}
            example_text = ", ".join(examples[:4]) or "－"
            lines.append(
                f"| {sid} | {label} | {m} | {cell['観点名']} | {cell['検索語']} "
                f"| {cell['関連語']} | {cell['検索式']} | {example_text} |")
    lines.append("")

    text = "\n".join(lines)
    with open(os.path.join(HERE, "results.md"), "w", encoding="utf-8") as f:
        f.write(text)
    print(text)


def _load_prev_annotations() -> Dict[Tuple[str, str, str, str], str]:
    """前回の判定（keyword_scope_check/annotations.csv）を読む。"""
    result = {}
    with open(os.path.join(PREV, "annotations.csv"), encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            result[(row["pattern_id"], row["subproblem_id"], row["lang"], row["term"])] = \
                row["category"]
    return result


if __name__ == "__main__":
    main()
