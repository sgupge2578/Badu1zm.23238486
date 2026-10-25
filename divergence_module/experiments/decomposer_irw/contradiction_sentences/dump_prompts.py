"""
dump_prompts.py
===============
contradiction の文の一覧を IR に入れた版の IRW のプロンプトの全文（2 回分）を，IR_1215 に当てて
prompt_irw.md に書き出す。LLM は呼ばない。2 回目の入力IR には，runs/run1 の 1 回目の呼び出しで一致した
出力（IR（v1））に，コードが文の一覧を足したものを入れる。

あわせて次を確かめる（満たさなければ書き出さない）:
  * コードで組み立てた 1 回目・2 回目の system・user が，runs/run1/calls.json で送ったものと一字一句一致する
  * 1 回目の system・user が，前回（../runs/run1）で送ったものとも一字一句一致する（1 回目は変えていない）
末尾の「変わった箇所の一覧」は，前回の run1 で送った 2 回目の user と行単位で比べて作る。
「# 入力IR」の本文（JSON）は，回ごとに 1 回目の出力が違うので比較から除く。
divergence_module/ から実行する:

    .venv/bin/python experiments/decomposer_irw/contradiction_sentences/dump_prompts.py
"""

import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(EXP))  # divergence_module/
sys.path.insert(0, os.path.join(ROOT, "src"))

from ir_loader import load_and_select  # noqa: E402
from ir_passthrough import load_json_strict, to_plain  # noqa: E402
from problem_decomposer_v2 import (  # noqa: E402
    V2Flags, _format_ir_json, _parse_elements, build_decomposition_prompt, build_goal_prompt,
    split_sentences, with_contradiction_sentences)

# 前回の資料の生成スクリプトの，行単位の比較の関数を使う
_spec = importlib.util.spec_from_file_location("dump_prompts_irw",
                                               os.path.join(EXP, "appendix", "dump_prompts_irw.py"))
_prev = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_prev)

RUN1 = os.path.join(HERE, "runs", "run1")
PREV_RUN1 = os.path.join(EXP, "runs", "run1")


def _sent(run_dir):
    with open(os.path.join(run_dir, "calls.json"), encoding="utf-8") as f:
        calls = json.load(f)["calls"]
    with open(os.path.join(run_dir, "ir_copy_check.json"), encoding="utf-8") as f:
        check = json.load(f)
    return [(c["system"], c["user"]) for c in calls], check


def _v1(check):
    call = check["calls"][0]
    raw = call["attempts"][call["success_attempt"] - 1]["json_tries"][-1]["raw"]
    return to_plain(load_json_strict(raw))


def main() -> int:
    os.chdir(ROOT)
    record = load_and_select("data/IR_1215.jsonl")
    card, v0 = record.objective_card, record.raw
    flags = V2Flags()  # IRW を含め，すべて有効（run1 と同じ）

    sent, check = _sent(RUN1)
    v1 = _v1(check)
    v1s = with_contradiction_sentences(v1, split_sentences(v1["objective_card"]["contradiction"]))
    elements = _parse_elements(v1["objective_card"]["objective_elements"], flags.c1b)
    s1, u1 = build_goal_prompt(card, flags, v0)
    s2, u2 = build_decomposition_prompt(card, 3, flags, elements, ir_record=v1s)

    n1 = len(check["calls"][0]["attempts"])
    if len(sent) != n1 + 1:
        raise SystemExit(f"run1 の呼び出しの数が想定と違います（{len(sent)} 件）")
    for i in range(n1):
        if sent[i] != (s1, u1):
            raise SystemExit(f"1 回目のプロンプトが，run1 で送った {i + 1} 件目と一致しません")
    if sent[n1] != (s2, u2):
        raise SystemExit("2 回目のプロンプトが，run1 で送ったものと一致しません")

    prev_sent, prev_check = _sent(PREV_RUN1)
    if prev_sent[0] != (s1, u1):
        raise SystemExit("1 回目のプロンプトが，前回の run1 で送ったものと一致しません")
    prev_s2, prev_u2 = prev_sent[-1]
    if prev_s2 != s2:
        raise SystemExit("2 回目の system が前回と変わっています（変えない想定）")
    prev_v1 = _v1(prev_check)

    lines = [
        "# 参考資料：IRW（案B）のプロンプト — contradiction の文の一覧を IR に入れた版（コードから組み立て）",
        "",
        "**このプロンプトは、`runs/run1/` で実際に送ったものと一字一句同じである**（`dump_prompts.py` で確かめた）。",
        "",
        "前回（`../appendix/prompt_irw.md`）からの変更（`docs/research_context.md` の方針 15、2026-10-26 改訂）：",
        "",
        "- C5 の contradiction の文の一覧を、プロンプトの補助の節（「# contradiction の文」）としてではなく、"
        "呼び出し 1 の照合の後にコードが `objective_card.contradiction_sentences`（contradiction の直後）として"
        "IR に追加してから、呼び出し 2 に渡す。LLM 呼び出しの入力を IR だけにするため。",
        "- 呼び出し 2 の照合の期待値は、一覧を追加した後の IR である。",
        "- 呼び出し 1 の system・user と、呼び出し 2 の system は変えていない（前回の run1 で送ったものと"
        "一字一句同じであることを確かめた）。",
        "",
        "入れたもの：",
        "",
        "- 呼び出し 1 の入力IR：`data/IR_1215.jsonl` のレコードを、そのまま JSON にしたもの。",
        f"- 呼び出し 2 の入力IR：run1 の呼び出し 1 で一致した出力（{check['calls'][0]['success_attempt']} 回目の試行。"
        "`runs/run1/ir_copy_check.json`）に、コードが `contradiction_sentences` を追加したもの。",
        "",
        f"文字数は、呼び出し 1 が system {len(s1)}・user {len(u1)}、呼び出し 2 が system {len(s2)}・user {len(u2)}。"
        f"前回の run1 の呼び出し 2 は user {len(prev_u2)}（入力IR の中の目標の要素は回ごとに違う）。",
        "",
        "## 呼び出し 1：目標要素の取り出し（1 回目の呼び出し）",
        "",
        "- 呼び出しの順番：1 / 2",
        "- 出力：入力IR 全体に `objective_card.objective_elements` を追加したもの",
        "", "### system", "", "```text", s1, "```", "", "### user", "", "```text", u1, "```", "",
        "## 呼び出し 2：問題分割（2 回目の呼び出し）",
        "",
        "- 呼び出しの順番：2 / 2",
        "- 出力：入力IR 全体に最上位の `problem_decomposition` を追加したもの",
        "", "### system", "", "```text", s2, "```", "", "### user", "", "```text", u2, "```", "",
        "## 前回（../appendix/prompt_irw.md）から変わった箇所の一覧",
        "",
        "呼び出し 1 の system・user と、呼び出し 2 の system は変わっていない。呼び出し 2 の user で変わった箇所を、"
        "前回の run1 で送ったものと行単位で比べて次に示す。「# 入力IR」の本文（JSON）は回ごとに違うので、比較では"
        f"「{_prev.IR_PLACEHOLDER}」に置き換えた（入力IR の中で増えたのは "
        "`objective_card.contradiction_sentences` だけである）。",
        "",
    ]
    before = _prev._without_ir(prev_u2, _format_ir_json(prev_v1))
    after = _prev._without_ir(u2, _format_ir_json(v1s))
    for n, (section, b, a) in enumerate(_prev._changes(before, after), start=1):
        lines += [f"### {n}. 節「{section}」", "", "前回：", ""] + _prev._block(b)
        lines += ["", "今回：", ""] + _prev._block(a) + [""]

    out = os.path.join(HERE, "prompt_irw.md")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"[完了] {os.path.relpath(out, ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
