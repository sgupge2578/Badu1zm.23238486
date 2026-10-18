"""
dump_prompts.py
===============
第2版（全フラグ有効）のプロンプトの全文（2 回分）を，IR_1215 に当てて prompt_v2_full.md に書き出す。
2 回目のプロンプトは 1 回目の出力で変わるため，runs/v2/run1 の目標の要素（1 回目の出力）を入れたものを示す。
あわせて，run1 で実際に送ったプロンプトと文字数が一致するかを calls.json で確かめる。
divergence_module/ から実行する:

    .venv/bin/python experiments/decomposer_v2/dump_prompts.py
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import evalcommon as ec  # noqa: E402
from ir_loader import load_and_select  # noqa: E402
from problem_decomposer_v2 import V2Flags, build_decomposition_prompt, build_goal_prompt  # noqa: E402


def main() -> int:
    os.chdir(ec.ROOT)
    card = load_and_select("data/IR_1215.jsonl").objective_card
    run1 = os.path.join(HERE, "runs", "v2", "run1")
    with open(os.path.join(run1, "problem_decomposition.json"), encoding="utf-8") as f:
        data = json.load(f)
    elements = data["ir_analysis"]["objective_elements"]
    flags = V2Flags()
    s1, u1 = build_goal_prompt(card, flags)
    s2, u2 = build_decomposition_prompt(card, 3, flags, elements)
    with open(os.path.join(run1, "calls.json"), encoding="utf-8") as f:
        calls = json.load(f)["calls"]
    sent = [(c["system_chars"], c["user_chars"]) for c in calls]
    match = sent[:1] == [(len(s1), len(u1))] and (len(s2), len(u2)) in sent[1:]
    lines = [
        "# 第2版のプロンプトの全文（IR_1215，全フラグ有効）",
        "",
        "`dump_prompts.py` が作る。2 回目のプロンプトの「目標の要素」は，runs/v2/run1 の 1 回目の出力。",
        f"run1 で実際に送ったプロンプトとの文字数の一致: {'一致' if match else '**不一致**'}"
        f"（送った: {sent}，ここに示したもの: {[(len(s1), len(u1)), (len(s2), len(u2))]}）",
        "",
        "## 1 回目（目標の要素の取り出し）",
        "", "### system", "", "```text", s1, "```", "", "### user", "", "```text", u1, "```", "",
        "## 2 回目（問題分割）",
        "", "### system", "", "```text", s2, "```", "", "### user", "", "```text", u2, "```", "",
    ]
    with open(os.path.join(HERE, "prompt_v2_full.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"[完了] prompt_v2_full.md（送ったプロンプトとの文字数の一致: {match}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
