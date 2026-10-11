"""
count_parity.py
===============
既存の keyword_plan.json を読み，日本語と英語の検索語の語数が単位ごとに一致しているかを数える
（ja_en_criteria.md の指標1）。LLM は呼ばない。

単位: 条件 B は ir_keywords 全体，旧方式の条件 C は部分問題，新方式の条件 C は観点（facet）。

実行（divergence_module/ から）:
    python experiments/advisor_feedback_1012/count_parity.py
"""

import glob
import json
import os
from typing import Dict, List, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(HERE)

# (表示名, ファイルの glob, 単位の種類)
SOURCES = [
    ("条件B（LLM＋辞書語の補強）", os.path.join(HERE, "condB_llm_keyword_plan.json"), "ir"),
    ("条件B（ルールベース、図3）", os.path.join(HERE, "fig3_condB_keyword_plan.json"), "ir"),
    ("旧方式の条件C（gpt-4o-mini）", os.path.join(EXP, "keyword_scope_check", "runs", "*.json"), "subproblem"),
    ("新方式（gpt-4o-mini、base）", os.path.join(EXP, "faceted_keywords", "runs", "gpt-4o-mini", "*.json"), "facet"),
    ("新方式（gpt-5.5、base）", os.path.join(EXP, "faceted_keywords", "runs", "gpt-5.5", "*.json"), "facet"),
    ("新方式（gpt-5.5、P0）", os.path.join(EXP, "central_concept_check", "runs", "P0", "*.json"), "facet"),
    ("新方式（gpt-5.5、P1）", os.path.join(EXP, "central_concept_check", "runs", "P1", "*.json"), "facet"),
    ("新方式（gpt-5.5、P2）", os.path.join(EXP, "central_concept_check", "runs", "P2", "*.json"), "facet"),
]


def _units(plan: Dict, kind: str) -> List[Tuple[int, int]]:
    """比べる単位ごとの (ja の語数, en の語数) を返す。"""
    if kind == "ir":
        kw = plan.get("ir_keywords") or {}
        return [(len(kw.get("ja", [])), len(kw.get("en", [])))]
    units: List[Tuple[int, int]] = []
    for sp in plan.get("subproblem_keywords", []):
        if kind == "subproblem":
            units.append((len(sp.get("ja", [])), len(sp.get("en", []))))
        else:
            for f in sp.get("facets", []):
                units.append((len(f.get("ja", [])), len(f.get("en", []))))
    return units


def main() -> None:
    lines = [
        "| 方式 | ファイル数 | 単位 | 単位数 | 語数が一致 | 語数の差の平均 | ja の計 | en の計 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    kind_label = {"ir": "IR 全体", "subproblem": "部分問題", "facet": "観点"}
    for label, pattern, kind in SOURCES:
        files = sorted(glob.glob(pattern))
        units: List[Tuple[int, int]] = []
        for path in files:
            with open(path, encoding="utf-8") as f:
                units.extend(_units(json.load(f), kind))
        if not units:
            continue
        same = sum(1 for ja, en in units if ja == en)
        diff = sum(abs(ja - en) for ja, en in units) / len(units)
        lines.append(
            f"| {label} | {len(files)} | {kind_label[kind]} | {len(units)} | "
            f"{same}（{same * 100 // len(units)}%） | {diff:.2f} | "
            f"{sum(u[0] for u in units)} | {sum(u[1] for u in units)} |"
        )
    print("\n".join(lines))


if __name__ == "__main__":
    main()
