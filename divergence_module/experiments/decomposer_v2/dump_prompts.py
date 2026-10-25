"""
dump_prompts.py
===============
第2版（C1a〜C6 を有効，C7 は無効＝run1 を実行したときの版）のプロンプトの全文（2 回分）を，IR_1215 に当てて prompt_v2_full.md に書き出す。
2 回目のプロンプトは 1 回目の出力で変わるため，runs/v2/run1 の目標の要素（1 回目の出力）を入れたものを示す。
あわせて，run1 で実際に送ったプロンプトと文字数が一致するかを calls.json で確かめる（一致しなければ書き出さない）。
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
    # run1 は C7（2026-10-21）・IRW（2026-10-26）の追加より前に実行したので，両方を無効にして再構成する
    flags = V2Flags(c7=False, irw=False)
    s1, u1 = build_goal_prompt(card, flags)
    s2, u2 = build_decomposition_prompt(card, 3, flags, elements)
    with open(os.path.join(run1, "calls.json"), encoding="utf-8") as f:
        calls = json.load(f)["calls"]
    sent = [(c["system_chars"], c["user_chars"]) for c in calls]
    built = [(len(s1), len(u1)), (len(s2), len(u2))]
    match = sent == built
    if not match:
        raise SystemExit(f"送信したプロンプトの文字数と一致しません（送った: {sent}，再構成: {built}）")
    lines = [
        "# 参考資料：第2版の run1 のプロンプト（コードから再構成）",
        "",
        "**コードから再構成したプロンプトである。run1 で実際に送信したプロンプトの文字数"
        f"（呼び出し 1：system {sent[0][0]}・user {sent[0][1]}、呼び出し 2：system {sent[1][0]}・user {sent[1][1]}）"
        "と一致することを確認した。送信記録そのものではない。**",
        "",
        "確かめた方法：`dump_prompts.py` が、`problem_decomposer_v2.py` の `build_goal_prompt()` と "
        "`build_decomposition_prompt()`（2 回目には run1 の `ir_analysis.objective_elements` を渡す）で組み立てた "
        "system・user の文字数（Python の `len()`）を、`runs/v2/run1/calls.json` の各呼び出しの "
        "`system_chars`・`user_chars`（送信時に同じく `len()` で記録した値）と、呼び出しの順に比べた。",
        "",
        "## 呼び出し 1：目標要素の取り出し（1 回目の呼び出し）",
        "",
        "- 呼び出しの順番：1 / 2",
        "- 役割：目標要素の取り出し（1 回目の呼び出し）",
        "", "### system", "", "```text", s1, "```", "", "### user", "", "```text", u1, "```", "",
        "## 呼び出し 2：問題分割（2 回目の呼び出し）",
        "",
        "- 呼び出しの順番：2 / 2",
        "- 役割：問題分割（2 回目の呼び出し）。「目標の要素」の節には、run1 の 1 回目の出力を入れている",
        "", "### system", "", "```text", s2, "```", "", "### user", "", "```text", u2, "```", "",
    ]
    with open(os.path.join(HERE, "prompt_v2_full.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"[完了] prompt_v2_full.md（送ったプロンプトとの文字数の一致: {match}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
