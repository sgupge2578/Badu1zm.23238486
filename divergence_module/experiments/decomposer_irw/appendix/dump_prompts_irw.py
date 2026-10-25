"""
dump_prompts_irw.py
===================
問題分割第2版の IRW（案B）のプロンプトの全文（2 回分）を，IR_1215 に当てて prompt_irw.md に書き出す。
LLM は呼ばない。2 回目の入力IR には，runs/run1 の 1 回目の呼び出しで一致した出力（IR（v1））を入れる。

あわせて次を確かめる（満たさなければ書き出さない）:
  * コードで組み立てた 1 回目の system・user が，runs/run1/calls.json で送った 1 回目の呼び出し
    （run1 では写し間違いで 2 回送った。その両方）と一字一句一致する
  * 2 回目の system・user が，run1 で送った 2 回目の呼び出しと一字一句一致する
末尾の「変わった箇所の一覧」は，提出済みの第2版（IRW・C7 なし。../../decomposer_v2/prompt_v2_full.md）の
プロンプトと行単位で比べて作る。「# 入力IR」の本文（箇条書きと JSON）は，全文を上に載せるので比較から除く。
divergence_module/ から実行する:

    .venv/bin/python experiments/decomposer_irw/appendix/dump_prompts_irw.py

注意: このスクリプトと prompt_irw.md は，contradiction の文の一覧を IR に入れる変更（2026-10-26）より前の
IRW のもの。その変更の後のコードでは呼び出し 2 のプロンプトが run1 と一致しないので，書き出さずに止まる。
作り直すときは，この資料を作ったコミット（0156440）のコードで実行する。変更後のプロンプトの資料は
../contradiction_sentences/prompt_irw.md にある。
"""

import difflib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(EXP))  # divergence_module/
sys.path.insert(0, os.path.join(ROOT, "src"))

from ir_loader import load_and_select  # noqa: E402
from ir_passthrough import load_json_strict, to_plain  # noqa: E402
from problem_decomposer import _format_ir  # noqa: E402
from problem_decomposer_v2 import (  # noqa: E402
    V2Flags, _format_ir_json, _parse_elements, build_decomposition_prompt, build_goal_prompt)

RUN1 = os.path.join(EXP, "runs", "run1")
IR_PLACEHOLDER = "（入力IRの本文。全文は上の各呼び出しの user にある）"


def _section_of(lines, index):
    """index 行目が属する節（「# 」で始まる直前の行）の見出し。"""
    for i in range(min(index, len(lines) - 1), -1, -1):
        if lines[i].startswith("# "):
            return lines[i][2:].strip()
    return "（先頭）"


def _changes(before: str, after: str):
    """前・後の文字列を行単位で比べ，（節の名前, 前の行, 後の行）の一覧を返す。"""
    a, b = before.split("\n"), after.split("\n")
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        # 変わった行の中に見出しがあれば，その節とする（節を丸ごと足した・除いた場合）
        heads = [x[2:].strip() for x in b[j1:j2] + a[i1:i2] if x.startswith("# ")]
        section = heads[0] if heads else (_section_of(b, j1) if j2 > j1 else _section_of(a, i1))
        out.append((section, a[i1:i2], b[j1:j2]))
    return out


def _block(lines):
    if not lines:
        return ["（なし）"]
    return ["```text"] + lines + ["```"]


def _without_ir(user: str, ir_text: str) -> str:
    if user.count(ir_text) != 1:
        raise SystemExit("プロンプトの中に入力IRの本文が 1 回だけ現れる想定と違います")
    return user.replace(ir_text, IR_PLACEHOLDER)


def main() -> int:
    os.chdir(ROOT)
    record = load_and_select("data/IR_1215.jsonl")
    card, v0 = record.objective_card, record.raw
    with open(os.path.join(RUN1, "calls.json"), encoding="utf-8") as f:
        calls = json.load(f)["calls"]
    with open(os.path.join(RUN1, "ir_copy_check.json"), encoding="utf-8") as f:
        check = json.load(f)

    goal_call = check["calls"][0]
    good = goal_call["attempts"][goal_call["success_attempt"] - 1]["json_tries"][-1]["raw"]
    v1 = to_plain(load_json_strict(good))
    flags = V2Flags()  # IRW を含め，すべて有効（run1 と同じ）
    elements = _parse_elements(v1["objective_card"]["objective_elements"], flags.c1b)

    s1, u1 = build_goal_prompt(card, flags, v0)
    s2, u2 = build_decomposition_prompt(card, 3, flags, elements, ir_record=v1)

    # run1 で送った呼び出し: 1 回目（目標の要素）が n1 回，2 回目（問題分割）が 1 回
    n1 = len(goal_call["attempts"])
    sent = [(c["system"], c["user"]) for c in calls]
    if len(sent) != n1 + 1:
        raise SystemExit(f"run1 の呼び出しの数が想定と違います（{len(sent)} 件）")
    for i in range(n1):
        if sent[i] != (s1, u1):
            raise SystemExit(f"1 回目のプロンプトが，run1 で送った {i + 1} 件目と一致しません")
    if sent[n1] != (s2, u2):
        raise SystemExit("2 回目のプロンプトが，run1 で送ったものと一致しません")

    # 提出済みの第2版（IRW・C7 なし）。2 回目の目標の要素は，同じ要素を箇条書きで入れたもの
    old = V2Flags.from_disabled(["IRW", "C7"])
    s1_old, u1_old = build_goal_prompt(card, old)
    s2_old, u2_old = build_decomposition_prompt(card, 3, old, elements)
    if (s1_old, s2_old) != (s1, s2):
        raise SystemExit("system が変わっています（IRW は system を変えない想定）")
    old_ir = _format_ir(card)

    lines = [
        "# 参考資料：問題分割第2版の IRW（案B）のプロンプト（コードから組み立て）",
        "",
        "**このプロンプトは、`../runs/run1/` で実際に送ったものと一字一句同じである**"
        "（`dump_prompts_irw.py` で確かめた）。",
        "",
        "IRW の内容（`docs/research_context.md` の設計の中心となる考え方 15、2026-10-26 決定）：",
        "",
        "- 呼び出し 1・2 とも、IR のレコード全体を JSON のまま「# 入力IR」に入れる（箇条書きへの変換をやめた）。",
        "- 呼び出し 1 は、IR 全体に `objective_card.objective_elements` を追加して出力させる。"
        "呼び出し 2 は、IR（v1）全体に最上位の `problem_decomposition` を追加して出力させる。",
        "- 出力は、受け取った IR の全項目を一字一句写しているかをコードで照合する。"
        "一致しなければ同じプロンプトで再試行し、それでも一致しなければエラーで終了する。",
        "- 出力スキーマは、IR の写しの部分（外側）だけを項目名と型にした。"
        "`objective_elements` と `patterns` の中身のスキーマは、第2版と同じ（2026-10-26 決定 A）。",
        "- C7 は IRW に吸収した。目標の要素は IR の中で渡るので、「# 目標の要素」の節はない。",
        "- system は呼び出し 1・2 とも第2版と同じ（確かめた）。",
        "- `--v2-disable IRW,C7` で無効にすると、提出済みの第2版（`../../decomposer_v2/prompt_v2_full.md`）"
        "と同じプロンプトになる。",
        "",
        "入れたもの：",
        "",
        "- 呼び出し 1 の入力IR：`data/IR_1215.jsonl` のレコードを、そのまま JSON にしたもの。",
        f"- 呼び出し 2 の入力IR：run1 の呼び出し 1 で一致した出力（{goal_call['success_attempt']} 回目の試行。"
        "`../runs/run1/ir_copy_check.json`）。",
        "",
        f"確かめたこと：組み立てた呼び出し 1 の system・user が、run1 で送った呼び出し 1（{n1} 回。"
        "写し間違いで再試行したため）と一致し、呼び出し 2 の system・user が、run1 で送った呼び出し 2 と一致する"
        "（`../runs/run1/calls.json` の `system`・`user`）。"
        f"文字数は、呼び出し 1 が system {len(s1)}・user {len(u1)}、呼び出し 2 が system {len(s2)}・user {len(u2)}。"
        f"提出済みの第2版は、呼び出し 1 が user {len(u1_old)}、呼び出し 2 が user {len(u2_old)}。",
        "",
        "## 呼び出し 1：目標要素の取り出し（1 回目の呼び出し）",
        "",
        "- 呼び出しの順番：1 / 2",
        "- 出力：入力IR 全体に `objective_card.objective_elements` を追加したもの",
        "", "### system", "", "```text", s1, "```", "", "### user", "", "```text", u1, "```", "",
        "## 呼び出し 2：問題分割（2 回目の呼び出し）",
        "",
        "- 呼び出しの順番：2 / 2",
        "- 出力：入力IR（v1）全体に最上位の `problem_decomposition` を追加したもの",
        "", "### system", "", "```text", s2, "```", "", "### user", "", "```text", u2, "```", "",
        "## 提出済みの第2版（prompt_v2_full.md）から変わった箇所の一覧",
        "",
        "呼び出し 1・2 の system は変わっていない。user で変わった箇所を、行単位で比べて次に示す。"
        "「# 入力IR」の本文（第2版は箇条書き、IRW は JSON）は全文を上に載せたので、比較では "
        f"「{IR_PLACEHOLDER}」に置き換えた。",
        "",
    ]
    for title, before, after in (
            ("呼び出し 1", _without_ir(u1_old, old_ir), _without_ir(u1, _format_ir_json(v0))),
            ("呼び出し 2", _without_ir(u2_old, old_ir), _without_ir(u2, _format_ir_json(v1)))):
        lines += [f"### {title}", ""]
        for n, (section, b, a) in enumerate(_changes(before, after), start=1):
            lines += [f"#### {title}-{n}. 節「{section}」", "", "第2版：", ""] + _block(b)
            lines += ["", "IRW：", ""] + _block(a) + [""]

    out = os.path.join(HERE, "prompt_irw.md")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"[完了] {os.path.relpath(out, ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
