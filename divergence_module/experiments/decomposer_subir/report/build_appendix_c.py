"""
build_appendix_c.py
===================
報告書「問題分割プロンプトの修正」の付録 C（Claude Code が付けた 3 つの判定の基準と判定の一覧）を
Word（.docx）で作る。報告書に差し込むか、別紙として渡す。
判定は analyze_v1.py の定数（VALUE_ONLY・OVERLAPS・CONTRADICTION_SHIFTS）から読み、手で書き写さない。
LLM は呼ばない。python-docx が必要。

実行（divergence_module/ から）:
    python experiments/decomposer_subir/report/build_appendix_c.py <出力先.docx>
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from docx import Document  # noqa: E402
from docx.shared import Pt  # noqa: E402

import analyze_v1 as v1  # noqa: E402
from build_report import SRC, bullet, heading, ir_loader, para, table  # noqa: E402

RUN_LABEL = {"run1": "1回目", "run2": "2回目", "run3": "3回目", "run4": "4回目", "run5": "5回目"}

# contradiction の 2 文目の読みに判定が左右される項目（CONTRADICTION_SHIFTS のうち）
READING_A_ITEMS = {("run1", "SP-001"), ("run2", "SP-001"), ("run4", "SP-001"), ("run5", "SP-001")}
READING_B_ITEMS = {("run4", "SP-004"), ("run5", "SP-005")}


def jp_runs(text: str) -> str:
    """判定の理由に書いた run1 などの表記を、本文に合わせて「1回目」にする。"""
    for run, label in RUN_LABEL.items():
        text = text.replace(run, label)
    return text


def subproblems(data):
    for p in data["patterns"]:
        for sp in p["subproblems"]:
            yield sp


def build(path: str) -> None:
    card = ir_loader.load_and_select(os.path.join(SRC, "..", "data", "IR_1215.jsonl")).objective_card
    runs = v1.load_runs()

    doc = Document()
    sec = doc.sections[0]
    for side in ("left_margin", "right_margin"):
        setattr(sec, side, Pt(56))

    heading(doc, "付録 C　判定の基準と判定の一覧", 1)
    para(doc, "7.1 に挙げた 3 つの判定（値や様子の表現だけからなる目標の要素か、「扱わないこと」の ID が"
              "「担当が別」か「実際に重なる」か、contradiction の言い換えで意味がずれているか）は、"
              "開発を支援している AI（Claude Code）が出力を読んで付けたものである。"
              "この付録に、判定の基準と、すべての判定を載せる。")
    para(doc, "ご確認いただきたいのは、(a) 基準が妥当か、(b) 基準どおりに判定されているか、の 2 点である。"
              "判定の対象は、修正後のプロンプト・gpt-5.5 の 5 回分の出力（別添の分割結果 5 ファイル）である。")
    para(doc, "なお、分割結果のファイルでは、「扱わないこと」に付いた ID を「重なる部分問題」という見出しで表示している。"
              "これは出力をファイルに書き出すプログラムが付けた見出しで、LLM が出力したのは ID の一覧だけである。"
              "見出しは判定の根拠にしていない。", size=9.5)

    # C.1 原文
    heading(doc, "C.1　元の IR の原文（判定で比べる対象）", 2)
    table(doc, [["項目", "原文"],
                ["objective", card.objective],
                ["contradiction", card.contradiction]], widths=[80, 400])

    # C.2 判定(1)
    heading(doc, "C.2　判定 (1)：値や様子の表現だけからなる目標の要素か", 2)
    para(doc, "基準：要素の引用から、時間帯（例：平日17〜20時）・量（例：30〜60分、必要最小限）・"
              "様子（例：無理なく、穏やかに）の表現と、「に」「こと」「状態」などの機能的な語を除く。"
              "達成すべき行為や対象を表す語（関わる時間の確保、食事づくり、片付けなど）が残らなければ"
              "「値・様子だけ」とする。")
    para(doc, "判定の対象は、分割エージェントが objective を分けた目標の要素すべてである。"
              "要素の名前ではなく、原文からの引用で判定した。")
    rows = [["実行", "ID", "目標の要素（引用）", "判定", "残った語・理由"]]
    for run, data in runs:
        for el in (data.get("ir_analysis") or {}).get("objective_elements") or []:
            reason = v1.VALUE_ONLY.get(run, {}).get(el["id"])
            rows.append([RUN_LABEL[run], el["id"], el.get("quote") or el.get("element", ""),
                         "値・様子だけ" if reason else "－", reason or ""])
    table(doc, rows, widths=[38, 26, 230, 60, 126], size=8.5)
    para(doc, "境界の例：「必要最小限の片付けを無理なく終えられる状態」は「片付け」が残るため「－」とした。",
          size=9.5)

    # C.3 判定(2)
    heading(doc, "C.3　判定 (2)：「扱わないこと」の ID は「担当が別」か「実際に重なる」か", 2)
    para(doc, "基準：「扱わないこと」の項目のうち、部分問題の ID が付いたものすべてを対象とする。"
              "項目の中心となる内容が、その部分問題自身の objective または「扱うこと」にも書かれていれば"
              "「実際に重なる」、書かれていなければ「担当が別」（その内容は ID の部分問題だけが扱う）とする。")
    para(doc, "境界の例：「送迎・調理・片付けの時間集中（SP-011）」を扱わないとした部分問題は、片付けは扱っているが、"
              "中心の「時間集中」は扱っていないため「担当が別」とした。項目の一部でも扱えば「重なる」とする基準にすると、"
              "件数は増える。")
    para(doc, "各部分問題の objective と「扱うこと」は、別添の分割結果で確かめられる。")
    rows = [["実行", "部分問題", "扱わないこと（相手の ID）", "判定", "理由（重なる場合）"]]
    for run, data in runs:
        for sp in subproblems(data):
            for i, item in enumerate(sp.get("scope_out") or []):
                ids = item.get("subproblem_ids") or []
                if not ids:
                    continue
                reason = v1.OVERLAPS.get((run, sp["subproblem_id"], i))
                rows.append([RUN_LABEL[run], sp["subproblem_id"], f"{item['content']}（{', '.join(ids)}）",
                             "実際に重なる" if reason else "担当が別", reason or ""])
    n_overlap = sum(1 for r in rows[1:] if r[3] == "実際に重なる")
    para(doc, f"計 {len(rows) - 1} 項目、うち「実際に重なる」{n_overlap} 項目。")
    table(doc, rows, widths=[38, 46, 210, 62, 124], size=8)

    # C.4 判定(3)
    heading(doc, "C.4　判定 (3)：contradiction の言い換えで意味がずれているか", 2)
    para(doc, "基準：部分問題の contradiction の内容が、引用した原文の意味（何と何が両立しにくいか、どの因果か）を"
              "変えているものを「ずれ」とする。部分問題に関わる部分だけに絞った要約・言い換えは「ずれ」としない。")
    para(doc, "前提：元の IR の contradiction の 2 文目「家事を減らすと納得度が下がり、子どもとの情緒的な関わりも"
              "増えにくい。」は、次の 2 通りに読める。")
    bullet(doc, "読み A：「家事を減らすと」が後ろの 2 つにかかる。家事を減らすと納得度が下がり、"
                "しかも（減らしても）子どもとの関わりは増えにくい。")
    bullet(doc, "読み B：「家事を減らすと」は「納得度が下がり」にだけかかる。関わりが増えにくいのは、"
                "家事を減らすこととは別の事実（限られた時間で家事をこなしていること）による。")
    para(doc, "部分問題の言い換えには、読み A に沿ったもの（「家事を減らしても関わりが増えにくい」、表の※A）と、"
              "読み B に沿ったもの（「時間内に家事をこなさねばならず、関わりが増えにくい」、表の※B）がある。"
              "原文はどちらとも決めていないため、今回の判定では、どちらかの読みに決めた言い換えを「ずれ」とした。"
              "どちらかの読みを正しいとする場合、その読みに沿った項目は「ずれ」から外れる。")
    shifts = {(run, sp_id): reason for run, sp_id, reason in v1.CONTRADICTION_SHIFTS}
    rows = [["実行", "部分問題", "contradiction の内容", "引用", "判定", "理由"]]
    for run, data in runs:
        for sp in subproblems(data):
            c = sp.get("contradiction") or {}
            key = (run, sp["subproblem_id"])
            mark = "ずれ"
            if key in READING_A_ITEMS:
                mark = "ずれ※A"
            elif key in READING_B_ITEMS:
                mark = "ずれ※B"
            rows.append([RUN_LABEL[run], sp["subproblem_id"], c.get("content") or "（なし）",
                         " / ".join(f"「{q}」" for q in c.get("quotes") or []) or "（なし）",
                         mark if key in shifts else "－", jp_runs(shifts.get(key, ""))])
    n_shift = sum(1 for r in rows[1:] if r[4] != "－")
    para(doc, f"計 {len(rows) - 1} 件、うち「ずれ」{n_shift} 件。")
    table(doc, rows, widths=[32, 40, 130, 130, 40, 108], size=7.5)

    doc.save(path)


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "付録C_判定の基準と一覧.docx"))
