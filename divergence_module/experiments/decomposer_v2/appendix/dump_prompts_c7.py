"""
dump_prompts_c7.py
==================
第2版に C7（目標の要素を JSON のまま 2 回目の呼び出しに渡す）を加えたときのプロンプトの全文（2 回分）を，
IR_1215 に当てて prompt_v2_c7.md に書き出す。LLM は呼び出さない。
2 回目の「目標の要素」の節には，runs/v2/run1/calls.json に保存した 1 回目の呼び出しの出力を入れる。

あわせて次を確かめる（満たさなければ書き出さない）:
  * 1 回目のプロンプトが，run1 で実際に送ったプロンプトと文字数で一致する（C7 は 1 回目を変えない）
  * C7 を無効にした 2 回目のプロンプトが，run1 で実際に送ったプロンプトと文字数で一致する
    （＝修正前の比較の基準が，提出済みの prompt_v2_full.md と同じである）
末尾の「変わった箇所の一覧」は，C7 無効（修正前）と有効（修正後）の 2 回目の user を行単位で比べて作る。
divergence_module/ から実行する:

    .venv/bin/python experiments/decomposer_v2/appendix/dump_prompts_c7.py
"""

import difflib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(HERE)
sys.path.insert(0, EXP)

import evalcommon as ec  # noqa: E402
from ir_loader import load_and_select  # noqa: E402
from problem_decomposer_v2 import (  # noqa: E402
    V2Flags, _parse_elements, build_decomposition_prompt, build_goal_prompt)


def _section_of(lines, index):
    """index 行目が属する節（「# 」で始まる直前の行）の見出し。"""
    for i in range(min(index, len(lines) - 1), -1, -1):
        if lines[i].startswith("# "):
            return lines[i][2:].strip()
    return "（先頭）"


def _changes(before: str, after: str):
    """修正前・修正後の文字列を行単位で比べ，（節の名前, 修正前の行, 修正後の行）の一覧を返す。"""
    a, b = before.split("\n"), after.split("\n")
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        section = _section_of(b, j1) if j2 > j1 else _section_of(a, i1)
        out.append((section, a[i1:i2], b[j1:j2]))
    return out


def _block(lines):
    if not lines:
        return ["（なし）"]
    return ["```text"] + lines + ["```"]


def main() -> int:
    os.chdir(ec.ROOT)
    card = load_and_select("data/IR_1215.jsonl").objective_card
    run1 = os.path.join(EXP, "runs", "v2", "run1")
    with open(os.path.join(run1, "calls.json"), encoding="utf-8") as f:
        calls = json.load(f)["calls"]
    first_output = json.loads(calls[0]["content"])
    flags = V2Flags(irw=False)
    elements = _parse_elements(first_output.get("objective_elements"), flags.c1b)

    s1, u1 = build_goal_prompt(card, flags)
    s2, u2 = build_decomposition_prompt(card, 3, flags, elements)
    old_flags = V2Flags(c7=False, irw=False)
    s1_old, u1_old = build_goal_prompt(card, old_flags)
    s2_old, u2_old = build_decomposition_prompt(card, 3, old_flags, elements)

    sent = [(c["system_chars"], c["user_chars"]) for c in calls]
    if (s1, u1) != (s1_old, u1_old) or sent[0] != (len(s1), len(u1)):
        raise SystemExit("1 回目のプロンプトが，run1 で送ったものと一致しません")
    if sent[1] != (len(s2_old), len(u2_old)):
        raise SystemExit(f"C7 を無効にした 2 回目のプロンプトが run1 と一致しません"
                         f"（送った: {sent[1]}，再構成: {(len(s2_old), len(u2_old))}）")
    if s2 != s2_old:
        raise SystemExit("2 回目の system が変わっています（C7 は system を変えない想定）")

    lines = [
        "# 参考資料：第2版に修正 C7 を加えたプロンプト（コードから組み立て）",
        "",
        "**このプロンプトでの実行はまだ行っていない。** 修正後のコードで組み立てたプロンプトであり、"
        "LLM には送っていない。修正後の処理のテストも、まだ実行していない。",
        "",
        "修正の内容（C7）：",
        "",
        "- 内容：呼び出し 1（目標要素の取り出し）が出力した `objective_elements` の JSON を、箇条書きに変換せず、"
        "`id`・`content`・`conditions`・`quotes` をすべて含めたまま、呼び出し 2（問題分割）のプロンプトの"
        "「# 目標の要素」の節に JSON として埋め込む。呼び出し 2 の手順 1 の説明文は、JSON を受け取ることと、"
        "引用（`quotes`）も変えずに使うことに合わせて最小限だけ直した。それ以外の指示と、元の IR の部分"
        "（「# 入力IR」「# contradiction の文」）の形式は変えていない。",
        "- 理由：修正前は、呼び出し 1 の出力（JSON。引用 `quotes` を含む）と呼び出し 2 の入力"
        "（箇条書き。引用なし）で形式がそろっていなかったため。",
        "- 呼び出し 1 は変更していない（system・user とも修正前と同じ文字列であることを確かめた）。",
        "- 修正は `V2Flags` のフラグ C7（既定は有効）で切り替える。`--v2-disable C7` で無効にすると、"
        "提出済みの第2版（`../prompt_v2_full.md`）と同じプロンプトになる。",
        "- 提出済みの第2版の結果（`runs/v2/`）は、C7 なしで得たものである。",
        "",
        "「# 目標の要素」の節に入れたもの：",
        "",
        "呼び出し 2 の「# 目標の要素」の節には、run1 の呼び出し 1 の出力（`runs/v2/run1/calls.json` の "
        "1 件目の `content`）を、第2版の正規化（`_parse_elements()`）を通して入れた。"
        "run1 の出力では、正規化の前後で内容は変わらない。",
        "",
        "確かめたこと：`dump_prompts_c7.py` が組み立てた呼び出し 1 の system・user の文字数と、"
        "C7 を無効にして組み立てた呼び出し 2 の system・user の文字数が、`runs/v2/run1/calls.json` の"
        f"送信時の記録（呼び出し 1：system {sent[0][0]}・user {sent[0][1]}、"
        f"呼び出し 2：system {sent[1][0]}・user {sent[1][1]}）と一致する。"
        f"修正後の呼び出し 2 は system {len(s2)}・user {len(u2)} 文字。",
        "",
        "## 呼び出し 1：目標要素の取り出し（1 回目の呼び出し）",
        "",
        "- 呼び出しの順番：1 / 2",
        "- 役割：目標要素の取り出し（1 回目の呼び出し）。修正前から変えていない",
        "", "### system", "", "```text", s1, "```", "", "### user", "", "```text", u1, "```", "",
        "## 呼び出し 2：問題分割（2 回目の呼び出し）",
        "",
        "- 呼び出しの順番：2 / 2",
        "- 役割：問題分割（2 回目の呼び出し）。「目標の要素」の節には、run1 の 1 回目の出力を JSON のまま入れている",
        "", "### system", "", "```text", s2, "```", "", "### user", "", "```text", u2, "```", "",
        "## 修正前（prompt_v2_full.md）から変わった箇所の一覧",
        "",
        "呼び出し 1 の system・user と、呼び出し 2 の system は変わっていない。"
        "呼び出し 2 の user で変わった箇所を、行単位で比べて次に示す。",
        "",
    ]
    for n, (section, before, after) in enumerate(_changes(u2_old, u2), start=1):
        lines += [f"### {n}. 節「{section}」", "", "修正前：", ""] + _block(before)
        lines += ["", "修正後：", ""] + _block(after) + [""]

    out = os.path.join(HERE, "prompt_v2_c7.md")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"[完了] {os.path.relpath(out, ec.ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
