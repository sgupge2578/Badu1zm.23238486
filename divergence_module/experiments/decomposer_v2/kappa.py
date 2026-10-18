"""
kappa.py
========
human_check.csv に記入された人の判定と，LLM の代表判定を比べる（PLAN.md 3.1，修正4）。
divergence_module/ から実行する:

    .venv/bin/python experiments/decomposer_v2/kappa.py

判定ごと（J1〜J4）に，単純一致率・Cohen の κ 係数・混同行列（行＝人，列＝LLM）を
human_check_results.md に書く。判定保留の項目は一致率から除き，人の判定の分布だけを示す。
human_label には，ラベルの値（target など）か表示名（達成する対象を含む など）を書く。
"""

import argparse
import csv
import os
import sys
from typing import Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import evalcommon as ec  # noqa: E402


def normalize(judge: str, text: str) -> Optional[str]:
    t = (text or "").strip()
    if not t:
        return None
    if t in ec.LABELS[judge]:
        return t
    for lb in ec.LABELS[judge]:
        if ec.LABEL_JA[lb] == t:
            return lb
    raise ValueError(f"{judge} のラベルとして読めません: {text}")


def cohen_kappa(pairs: List[Tuple[str, str]], labels: List[str]) -> Optional[float]:
    """Cohen の κ 係数。偶然の一致が 1 の場合（両者が同じ 1 ラベルだけ）は定義できないので None。"""
    n = len(pairs)
    if n == 0:
        return None
    po = sum(1 for h, m in pairs if h == m) / n
    pe = sum((sum(1 for h, _ in pairs if h == lb) / n) * (sum(1 for _, m in pairs if m == lb) / n)
             for lb in labels)
    if pe >= 1.0:
        return None
    return (po - pe) / (1 - pe)


def confusion(pairs: List[Tuple[str, str]], labels: List[str]) -> Dict[str, Dict[str, int]]:
    return {h: {m: sum(1 for x, y in pairs if x == h and y == m) for m in labels} for h in labels}


def compute(human_rows: List[Dict[str, str]], key_rows: List[Dict[str, str]]) -> Dict[str, Dict]:
    key = {r["check_id"]: r for r in key_rows}
    out: Dict[str, Dict] = {}
    for judge in ec.JUDGES:
        labels = ec.LABELS[judge]
        pairs, holds, blank = [], [], 0
        for r in human_rows:
            if r["judge"] != judge:
                continue
            h = normalize(judge, r.get("human_label", ""))
            k = key[r["check_id"]]
            if h is None:
                blank += 1
                continue
            if k["llm_status"] != "confirmed":
                holds.append(h)
                continue
            pairs.append((h, k["llm_label"]))
        out[judge] = {
            "n": len(pairs), "blank": blank,
            "agreement": (sum(1 for h, m in pairs if h == m) / len(pairs)) if pairs else None,
            "kappa": cohen_kappa(pairs, labels),
            "confusion": confusion(pairs, labels),
            "hold_human": {lb: holds.count(lb) for lb in labels},
        }
    return out


def to_markdown(res: Dict[str, Dict]) -> str:
    lines = ["# 人による確認と LLM の判定の一致", "",
             "`kappa.py` が human_check.csv と human_check_key.csv から作る。行＝人の判定，列＝LLM の代表判定。",
             "判定保留の項目は一致率と κ 係数から除き，人の判定の分布だけを示す。", ""]
    for judge, r in res.items():
        labels = ec.LABELS[judge]
        lines.append(f"## {judge}")
        lines.append("")
        if r["n"] == 0:
            lines.append(f"記入済みの項目なし（未記入 {r['blank']} 件）")
            lines.append("")
            continue
        kappa = "定義できない（判定が 1 つのラベルに偏っている）" if r["kappa"] is None else f"{r['kappa']:.3f}"
        lines.append(f"- 比べた項目: {r['n']}（未記入 {r['blank']}）")
        lines.append(f"- 単純一致率: {r['agreement']:.3f}")
        lines.append(f"- κ 係数: {kappa}")
        lines.append("")
        lines.append("| 人 ＼ LLM | " + " | ".join(ec.LABEL_JA[m] for m in labels) + " |")
        lines.append("|---|" + "---|" * len(labels))
        for h in labels:
            lines.append(f"| {ec.LABEL_JA[h]} | " + " | ".join(str(r["confusion"][h][m]) for m in labels) + " |")
        lines.append("")
        if any(r["hold_human"].values()):
            lines.append("判定保留の項目の人の判定: " + "，".join(
                f"{ec.LABEL_JA[lb]} {n}" for lb, n in r["hold_human"].items()))
            lines.append("")
    return "\n".join(lines)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--dir", default=HERE)
    args = p.parse_args()
    with open(os.path.join(args.dir, "human_check.csv"), encoding="utf-8-sig") as f:
        human = list(csv.DictReader(f))
    with open(os.path.join(args.dir, "human_check_key.csv"), encoding="utf-8-sig") as f:
        key = list(csv.DictReader(f))
    md = to_markdown(compute(human, key))
    with open(os.path.join(args.dir, "human_check_results.md"), "w", encoding="utf-8") as f:
        f.write(md)
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
