"""
decomp_check.py
===============
実験1の2: 問題分割を 5 回実行した結果（runs_decomposition/run<n>.json）について、
部分問題に「納得感」またはその言い換えが出るかを、項目ごとに数える。

判定には central_concepts.json の SP-003 の pattern を使う。比較のため、
固定の分割結果（data/decompositions/IR_1215_decomposition_1005.json）も同じ方法で数える。

実行（divergence_module/ から）:
    python experiments/central_concept_check/decomp_check.py
出力: decomposition_results.md
"""

from __future__ import annotations

import glob
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
FIELDS = ["name", "description", "search_intent", "constraints"]


def main() -> None:
    with open(os.path.join(HERE, "central_concepts.json"), encoding="utf-8") as f:
        concepts = json.load(f)
    core = re.compile(concepts["SP-003"]["pattern"], re.IGNORECASE)
    related = re.compile(concepts["_ir_extraction"]["related_pattern"], re.IGNORECASE)

    paths = sorted(glob.glob(os.path.join(HERE, "runs_decomposition", "run*.json")))
    paths.append(os.path.join(ROOT, "data", "decompositions", "IR_1215_decomposition_1005.json"))

    lines = ["# 問題分割に「納得感」が出るか", "",
             "判定: central_concepts.json の SP-003 の pattern（言い換えを含む）。"
             "「手作り関連」は related_pattern（手作り・こだわり・罪悪感など）に当たる部分問題の数。", "",
             "| 実行 | パターン数 | 部分問題数 | 手作り関連の部分問題 | 納得感（言い換え含む）が出た部分問題 "
             "| 出た項目（name / description / search_intent / constraints） |",
             "|---|---|---|---|---|---|"]
    details = []
    for path in paths:
        label = os.path.basename(path).replace(".json", "")
        if "IR_1215" in label:
            label = "固定の分割結果（参考）"
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        n_sp = n_rel = n_core = 0
        field_hits = {k: 0 for k in FIELDS}
        for p in data["patterns"]:
            for sp in p["subproblems"]:
                n_sp += 1
                texts = {k: (" ".join(sp[k]) if isinstance(sp[k], list) else sp[k]) for k in FIELDS}
                joined = " ".join(texts.values())
                if related.search(joined) or core.search(joined):
                    n_rel += 1
                hit_fields = [k for k in FIELDS if core.search(texts[k])]
                if hit_fields:
                    n_core += 1
                    for k in hit_fields:
                        field_hits[k] += 1
                    details.append(f"| {label} | {p['pattern_id']}/{sp['subproblem_id']} {sp['name']} "
                                   f"| {', '.join(hit_fields)} "
                                   f"| {', '.join(sorted(set(m.group(0) for m in core.finditer(joined))))} |")
        lines.append(f"| {label} | {len(data['patterns'])} | {n_sp} | {n_rel} | {n_core} "
                     f"| {' / '.join(str(field_hits[k]) for k in FIELDS)} |")
    lines += ["", "## 納得感（言い換え含む）が出た部分問題", "",
              "| 実行 | 部分問題 | 出た項目 | 一致した語 |", "|---|---|---|---|"] + details
    text = "\n".join(lines)
    with open(os.path.join(HERE, "decomposition_results.md"), "w", encoding="utf-8") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()
