"""s4_filter_check の run1〜4 の ir_s4.json から部分問題版 IR を作り，確かめた結果を summary.md に書く。

LLM は呼ばない。divergence_module/ から実行する:
    .venv/bin/python experiments/subproblem_ir_check/build_and_check.py
"""
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))

import subproblem_ir_builder as b  # noqa: E402
from ir_loader import load_and_select  # noqa: E402
from solution_inspector import sentence_items  # noqa: E402

SRC = os.path.join(HERE, "..", "s4_filter_check", "runs")
RUNS = ["run1", "run2", "run3", "run4"]


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:12]


def main():
    lines = ["# 部分問題版 IR の生成の確認（2026-12-21）", "",
             "s4_filter_check の run1〜4 の ir_s4.json から作った。LLM は呼んでいない。", "",
             "| run | 分割軸 | 部分問題 | 名前 | 目標の要素 | 引用した C の文 | 説明の引用数（P/O/C/TU/V） | background の文字数 | 元の IR にない文字列 | 読み込み | 点検の項目 |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    totals = {"count": 0, "unknown": 0, "empty_bg": 0}
    for run in RUNS:
        src = os.path.join(SRC, run, "ir_s4.json")
        before = sha(src)
        with open(src, encoding="utf-8") as f:
            parent = json.load(f)
        out = os.path.join(HERE, "runs", run)
        index = b.write_all(parent, out)
        assert sha(src) == before, "親の IR が変わった"
        sentences = parent["objective_card"]["contradiction_sentences"]
        for e in index["subproblem_irs"]:
            path = os.path.join(out, b.SUBDIR, e["file"])
            with open(path, encoding="utf-8") as f:
                ir = json.load(f)
            rec = load_and_select(path)
            ok_load = rec.session_id == ir["session_id"] and rec.objective_card.problem == ir["objective_card"]["problem"]
            items = [i["id"] for i in sentence_items(ir)]
            unknown = b.unknown_strings(ir, parent)
            card = ir["objective_card"]
            counts = "/".join(str(len(card[f"{k}_root_explanation"]))
                              for k in ("problem", "objective", "contradiction", "target_user", "value"))
            cnums = ",".join(f"C{sentences.index(q) + 1}" if q in sentences else "?"
                             for q in e["contradiction_quotes"])
            totals["count"] += 1
            totals["unknown"] += len(unknown)
            totals["empty_bg"] += 0 if card["background"] else 1
            lines.append(f"| {run} | {e['pattern_id']} | {e['subproblem_id']} | {e['name']} | "
                         f"{','.join(e['goal_elements'])} | {cnums} | {counts} | {len(card['background'])} | "
                         f"{len(unknown)} | {'○' if ok_load else '×'} | {','.join(items)} |")
    lines += ["", f"- 部分問題版 IR: {totals['count']} 件",
              f"- 元の IR・部分問題にない文字列: {totals['unknown']} か所",
              f"- background が空のもの: {totals['empty_bg']} 件",
              "- 親の IR（ir_s4.json）は変わっていない（ハッシュで確認）", ""]
    with open(os.path.join(HERE, "summary.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print("\n".join(lines[-6:]))


if __name__ == "__main__":
    main()
