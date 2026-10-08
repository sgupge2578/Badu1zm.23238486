"""
build_interpretations.py
========================
実験2: P1・P2 で LLM が示した中心概念の解釈が IR の記述と合っているかの判定（人手）を
interpretations.csv に書き出す。全 60 件（2 条件 × 6 部分問題 × 5 回）の解釈を全文読んで判定した。

判定基準:
    合っている     : IR の該当記述の核となる要素を含み、IR と矛盾しない
    一部合っている : 核は合っているが、IR に無い要因を主要な要因として加えている
    合っていない   : IR の記述と矛盾する、または核を取り違えている
あわせて SP-003 では、IR の contradiction_root_explanation[0] に書かれた納得感の具体的な条件
（自分の調味・主食主菜副菜＋汁物・野菜量）に触れているかを ir_specific 列に記録する。

実行（divergence_module/ から）:
    python experiments/central_concept_check/build_interpretations.py
"""

from __future__ import annotations

import csv
import glob
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
SPECIFIC = re.compile(r"調味|主食|主菜|副菜|汁物|野菜量")

# 既定は「合っている」。それ以外だけを書く: (条件, 部分問題, 実行) → (判定, 理由)
OVERRIDES = {
    ("P1", "SP-004", "DP-002_run3"): ("一部合っている", "罪悪感・手作り規範は IR と合うが、IR に無い「節約」を衝突する価値観に挙げている"),
    ("P1", "SP-005", "DP-003_run5"): ("一部合っている", "時間圧・認知的負荷は IR と合うが、IR に無い「家事分担への不公平感」を要因に挙げている（IR は「夫と分担しつつも夕方のタスク集中が負担」）"),
}


def main() -> None:
    rows = []
    for cond in ("P1", "P2"):
        for path in sorted(glob.glob(os.path.join(HERE, "runs", cond, "*.json"))):
            run = os.path.basename(path).replace(".json", "")
            with open(path, encoding="utf-8") as f:
                plan = json.load(f)
            for k in plan["subproblem_keywords"]:
                cc = k["central_concept"]
                verdict, reason = OVERRIDES.get(
                    (cond, k["subproblem_id"], run),
                    ("合っている", "IR の該当記述の核となる要素を含み、矛盾しない"))
                specific = ""
                if k["subproblem_id"] == "SP-003":
                    specific = "あり" if SPECIFIC.search(cc.get("interpretation", "")) else "なし"
                rows.append([cond, k["subproblem_id"], run, cc.get("concept", ""),
                             cc.get("importance", ""), verdict, specific, reason,
                             cc.get("interpretation", "")])
    with open(os.path.join(HERE, "interpretations.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["condition", "subproblem_id", "run", "concept", "importance", "verdict",
                    "ir_specific", "reason", "interpretation"])
        w.writerows(rows)
    sp3 = [r for r in rows if r[1] == "SP-003"]
    for cond in ("P1", "P2"):
        n = sum(1 for r in sp3 if r[0] == cond and r[6] == "あり")
        print(f"{cond} SP-003: IR の具体的な条件に触れた解釈 {n}/5")
    print(f"interpretations.csv: {len(rows)} 行")


if __name__ == "__main__":
    main()
