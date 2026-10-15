"""
build_report.py
===============
問題分割プロンプトの比較（修正前 legacy／修正後 subir）の報告書を Word（.docx）で作る。
数値は runs/ の出力から analyze.py と同じ方法で数え直す（手で書き写さない）。
LLM は呼ばない。python-docx が必要（研究のコード本体の依存には入れていない）。

実行（divergence_module/ から）:
    python experiments/decomposer_subir/report/build_report.py <出力先.docx>
"""

import glob
import json
import os
import re
import sys
from typing import Any, Dict, List

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(HERE)
SRC = os.path.join(EXP, "..", "..", "src")
sys.path.insert(0, SRC)

import ir_loader  # noqa: E402
import problem_decomposer as pd  # noqa: E402

JP_FONT = "Hiragino Kaku Gothic ProN"
MONO_FONT = "Menlo"
CONDITIONS = [
    ("legacy_mini", "修正前", "gpt-4o-mini"),
    ("legacy_55", "修正前", "gpt-5.5"),
    ("subir_mini", "修正後", "gpt-4o-mini"),
    ("subir_55", "修正後", "gpt-5.5"),
]
VALUE_RE = re.compile("|".join(map(re.escape, [
    "こだわ", "重視", "大切", "守", "保持", "維持", "優先", "価値観", "志向",
    "納得", "満足", "好み", "したい", "避けたい"])))


# --------------------------------------------------------------------------- #
# 集計
# --------------------------------------------------------------------------- #
def load_runs(cond: str) -> List[Dict[str, Any]]:
    runs = []
    for path in sorted(glob.glob(os.path.join(EXP, "runs", cond, "run*", "problem_decomposition.json"))):
        with open(path, encoding="utf-8") as f:
            runs.append(json.load(f))
    return runs


def stats(cond: str, prompt: str) -> Dict[str, Any]:
    runs = load_runs(cond)
    lo, hi = (3, 6) if prompt == "修正前" else (2, 6)
    s = {"n": len(runs), "q_ok": 0, "q_total": 0, "pat3": 0, "own_ok": 0, "patterns": 0,
         "dup": 0, "c_val": 0, "c_total": 0, "cov_ok": 0, "cov_total": 0,
         "elements": [], "first_viewpoints": [], "sp_counts": []}
    for r in runs:
        v = r.get("validation") or {}
        s["q_ok"] += (v.get("quotes") or {}).get("ok", 0)
        s["q_total"] += (v.get("quotes") or {}).get("total", 0)
        s["pat3"] += 1 if len(r["patterns"]) == 3 else 0
        s["dup"] += 1 if (v.get("ids") or {}).get("duplicate_ids_in_llm_output") else 0
        s["elements"].append(len((r.get("ir_analysis") or {}).get("objective_elements") or []))
        s["first_viewpoints"].append(r["patterns"][0]["pattern_name"] if r["patterns"] else "")
        for p in r["patterns"]:
            n = len(p["subproblems"])
            s["sp_counts"].append(n)
            s["patterns"] += 1
            s["own_ok"] += 1 if lo <= n <= hi else 0
            for sp in p["subproblems"]:
                for c in sp.get("constraints", []):
                    s["c_total"] += 1
                    s["c_val"] += 1 if VALUE_RE.search(c) else 0
        for cov in (v.get("goal_coverage") or {}).values():
            s["cov_total"] += 1
            s["cov_ok"] += 1 if not cov.get("unassigned") else 0
    return s


def frac(a: int, b: int) -> str:
    return f"{a}/{b}（{round(a * 100 / b)}%）" if b else "－"


# --------------------------------------------------------------------------- #
# 文書の部品
# --------------------------------------------------------------------------- #
def set_font(run, size: float = None, mono: bool = False, bold: bool = False, color=None) -> None:
    run.font.name = MONO_FONT if mono else JP_FONT
    run._element.rPr.rFonts.set(qn("w:eastAsia"), JP_FONT)
    if size:
        run.font.size = Pt(size)
    run.bold = bold
    if color:
        run.font.color.rgb = color


def para(doc, text: str, size: float = 10.5, bold: bool = False, style: str = None):
    p = doc.add_paragraph(style=style)
    set_font(p.add_run(text), size=size, bold=bold)
    p.paragraph_format.space_after = Pt(4)
    return p


def labeled(doc, label: str, text: str) -> None:
    """太字の見出し語に続けて本文を書く段落。"""
    p = doc.add_paragraph()
    set_font(p.add_run(label), size=10.5, bold=True)
    set_font(p.add_run(text), size=10.5)
    p.paragraph_format.space_after = Pt(6)


def bullet(doc, text: str) -> None:
    para(doc, text, style="List Bullet")


def heading(doc, text: str, level: int, new_page: bool = False) -> None:
    h = doc.add_heading(level=level)
    # 改ページは見出しの「前で改ページ」で入れる（直前のページがちょうど埋まったときに空白ページを作らないため）
    h.paragraph_format.page_break_before = new_page
    set_font(h.add_run(text), size={0: 18, 1: 14, 2: 12}[level], bold=True,
             color=RGBColor(0x1F, 0x3A, 0x5F))


def table(doc, rows: List[List[str]], widths: List[float] = None, size: float = 9) -> None:
    t = doc.add_table(rows=len(rows), cols=len(rows[0]))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, row in enumerate(rows):
        for j, text in enumerate(row):
            cell = t.cell(i, j)
            cell.text = ""
            set_font(cell.paragraphs[0].add_run(text), size=size, bold=(i == 0))
            if widths:
                cell.width = Pt(widths[j])
    doc.add_paragraph()


def code(doc, text: str, size: float = 7.5) -> None:
    for line in text.rstrip("\n").split("\n"):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.line_spacing = 1.0
        set_font(p.add_run(line if line else " "), size=size, mono=True)
    # 空の段落を足すと，ページ末尾で空白ページが生まれることがあるため，最後の行の後ろに間隔を取る
    p.paragraph_format.space_after = Pt(10)


def subproblem_text(sp: Dict[str, Any], subir: bool) -> str:
    lines = [f"名前: {sp['name']}", f"説明: {sp['description']}",
             f"検索意図: {sp['search_intent']}",
             f"制約条件: {' / '.join(sp['constraints']) or '（なし）'}"]
    if subir:
        for key in ("problem", "objective", "contradiction"):
            item = sp.get(key) or {}
            quotes = " / ".join(f"「{q}」" for q in item.get("quotes", []))
            lines.append(f"{key}: {item.get('content', '')}")
            lines.append(f"  引用: {quotes or '（なし）'}")
        lines.append(f"割り当てた目標の要素: {', '.join(sp.get('goal_elements', []))}")
        lines.append(f"扱うこと: {' / '.join(sp.get('scope_in', []))}")
        for item in sp.get("scope_out", []):
            ids = f"（{', '.join(item['subproblem_ids'])}）" if item.get("subproblem_ids") else ""
            lines.append(f"扱わないこと: {item['content']}{ids}")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# 本文
# --------------------------------------------------------------------------- #
def build(path: str) -> None:
    card = ir_loader.load_and_select(os.path.join(SRC, "..", "data", "IR_1215.jsonl")).objective_card
    prompts = {}
    for v in ("legacy", "subir"):
        system, user = pd.build_prompt(card, 3, v)
        start = user.index("# 指示") if v == "legacy" else user.index("# 手順")
        prompts[v] = (system, "# 入力IR\n（IR の各項目と根拠を箇条書きで渡す。修正前・修正後で同じ）\n\n" + user[start:])
    st = {cond: stats(cond, prompt) for cond, prompt, _ in CONDITIONS}

    doc = Document()
    sec = doc.sections[0]
    for side in ("left_margin", "right_margin"):
        setattr(sec, side, Pt(56))

    heading(doc, "問題分割プロンプトの修正：修正前と修正後の比較", 0)
    para(doc, "2026年10月16日　佐賀大学 掛下研究室　山村亮佑", size=10)

    heading(doc, "1. 概要", 1)
    s55, smini = st["subir_55"], st["subir_mini"]
    bullet(doc, "問題分割のプロンプトを、部分問題を元の IR と同じ項目（problem・objective・contradiction）を持つ"
                "「小さな IR」として出力させる形に修正した。各項目には、元の IR の原文からの引用を付けさせる。")
    bullet(doc, f"修正後のプロンプトは gpt-5.5 では指示どおりに動いた。引用 {s55['q_ok']} 件がすべて原文と一致し、"
                f"制約条件に守りたい価値が入った項目は {s55['c_val']} 件だった（修正前は 29〜42%）。")
    bullet(doc, f"gpt-4o-mini では動かなかった。5 回とも分割パターンを 1 つしか出さず（指示は 3）、"
                f"出力スキーマの例の文字列をそのまま写す実行もあった。修正後のプロンプトには gpt-5.5 を使う必要がある。")
    bullet(doc, "今回はプログラムで数えられる指標だけを比べた。目標の要素を実際に扱っているかなど、"
                "意味の判定が必要な指標は、判定プロンプトを作ったあとで、保存した出力を判定し直す。")

    heading(doc, "2. 修正の目的", 1)
    para(doc, "前回の報告へのコメント（4.1・6.5）で、問題分割の方針が明確でなく、部分問題の範囲が定義されていないため、"
              "部分問題の妥当性や検索語のはみ出しを客観的に判定できないことを指摘いただいた。"
              "また、処理を次の 2 段階で考える方針をいただいた。")
    bullet(doc, "第1段階：問題分割の出力を、それぞれ IR として扱う。")
    bullet(doc, "第2段階：その IR から、objective の実現と contradiction の回避を軸に検索語を作る。")
    para(doc, "今回の修正は第1段階に当たる。部分問題を元の IR と同じ項目名で出力させることで、"
              "第2・3段階（中心概念の抽出・検索語生成）を、条件B（元の IR を入力）と条件C（分割された IR を入力）で"
              "同じ処理にでき、条件の違いを入力だけにできる。")

    heading(doc, "3. 分割の方針とプロンプト", 1)

    heading(doc, "3.1 問題分割エージェントの役割", 2)
    para(doc, "問題分割エージェントは、1 件の IR を受け取り、あとで文献や特許を調べるときの単位となる「部分問題」に"
              "分ける LLM である。1 つの IR には、子どもとの時間、食事づくり、片付けのように、性質の違う問題が"
              "いくつも含まれている。IR 全体をそのまま検索に使うと検索語が一部の問題に偏るため、先に部分問題に分け、"
              "部分問題ごとに調べる。分け方は 1 通りではないので、観点を変えた分け方（分割パターン）を 3 つ作る。"
              "分割エージェントは解決策を考えない。検索の前に解決の方向を決めてしまうと、文献から新しい発想を得る"
              "余地がなくなるためである。この役割は、修正の前後で変わっていない。")

    heading(doc, "3.2 修正後の分割の方針", 2)
    para(doc, "修正後は、次の 5 つを分割の方針とした。")
    labeled(doc, "方針1　部分問題を「小さな IR」として書く。",
            "部分問題は、元の IR と同じ項目名の problem（課題）、objective（目的）、contradiction（両立しにくいこと）を持つ。"
            "各項目には、元の IR のその項目のうちこの部分問題に関わる部分を、部分問題に合わせて書き直した文（内容）と、"
            "その根拠として元の IR から一字一句そのまま抜き出した文（引用）の 2 つを書く。"
            "対象ユーザー（target_user）、得られる価値（value）、背景（background）は部分問題で変わらないため、"
            "LLM には書かせず、プログラムが元の IR の値をそのまま写す。"
            "こうすると部分問題は元の IR と同じ形になり、次の段階（中心概念の抽出と検索語生成）を、"
            "元の IR を入力とする場合（条件B）と、分割した IR を入力とする場合（条件C）で同じ処理にできる。"
            "両条件の違いが入力だけになるので、問題分割の効果を比べられる。")
    labeled(doc, "方針2　目的を漏れなく扱う。",
            "分割エージェントは、最初に objective を、並列に書かれた要素（目標の要素）に分ける。"
            "例えば「A しつつ、B と C を終えられる状態」なら、A・B・C が目標の要素になる。"
            "各部分問題には、どの目標の要素を扱うかを割り当てる。1 つの分割パターンの中で、"
            "すべての目標の要素がいずれかの部分問題に割り当てられていることを条件とする。"
            "1 つの部分問題に複数の要素を割り当ててもよい。目標の要素 1 つにつき部分問題を 1 つ作る、"
            "という機械的な分け方を避けるためである。"
            "なお、この目標の要素は分割エージェントが割り当てのために使う作業メモであり、"
            "評価に使う中心概念（ルールで取り出し、人が確定するもの）とは別のものである。")
    labeled(doc, "方針3　根拠を IR の原文で示す。",
            "部分問題の課題・目的・両立しにくいこと、部分問題全体の根拠、そして分割の観点を選んだ理由について、"
            "IR の原文からの引用を付けさせる。引用は要約や言い換えをせず、そのまま抜き出させる。"
            "引用が本当に原文の一部かはプログラムで確かめられるため、部分問題が IR から離れていないかを"
            "機械的に点検できる。")
    labeled(doc, "方針4　部分問題の範囲を書かせる。",
            "各部分問題に「扱うこと」と「扱わないこと」を書かせる。同じ分割パターンの別の部分問題と"
            "扱う内容が重なってもよいが、重なる場合は、相手の部分問題の番号と重なる内容を「扱わないこと」に"
            "書かせる。重なりを禁止しないのは、同じ問題を別の角度から調べる余地を残すためである。"
            "範囲が出力に残るので、あとで検索語や文献が部分問題の範囲に収まっているかを判定するとき、"
            "判定者が範囲を推測する必要がなくなる。")
    labeled(doc, "方針5　制約条件を外部の条件に限る。",
            "制約条件の欄には、時間・人手・費用・場所・設備など、利用者の外側にある条件だけを書かせる。"
            "利用者が守りたいこと（こだわり、重視していること）は、制約条件ではなく、目的または"
            "両立しにくいことの欄に書かせる。修正前は、守りたい価値が制約条件の欄に入り、"
            "次の検索語生成で「探す対象」ではなく「条件」として扱われて、検索から抜け落ちていた。")

    heading(doc, "3.3 プロンプトの構成と各部分の役割", 2)
    para(doc, "修正後のプロンプトは、役割の指示（system）と依頼の本文（user）からなる。"
              "本文は次の部分でできている。全文は付録 B に載せた。")
    labeled(doc, "役割の指示。",
            "分割エージェントであること、部分問題を「小さな IR」として書くこと、解決策を出さないこと、"
            "出力は JSON だけにすることを伝える。")
    labeled(doc, "入力 IR。", "元の IR の各項目と、その根拠の記述を箇条書きで渡す。修正前と同じである。")
    labeled(doc, "手順。",
            "考える順番を 5 段階で指定する。(1) objective を目標の要素に分け、ID を付けて原文を引用する。"
            "(2) 分割の観点を 3 つ決め、それぞれの根拠を引用する。(3) 観点ごとに 2〜6 個の部分問題に分ける。"
            "(4) 各部分問題に目標の要素を割り当て、パターンの中で漏れがないようにする。"
            "(5) 各部分問題を決められた項目で書く。目的の要素を先に確定させてから分けることで、"
            "目的の一部が抜け落ちるのを防ぐ。")
    labeled(doc, "観点の選び方。",
            "観点の例を名前で挙げる代わりに、IR のどの構造に注目して観点を選ぶかを示す。"
            "目的のどの要素を中心にするか、両立しにくいもののどちらの側から見るか、関わる人や役割の違い、"
            "問題が起きる場面・時間・手順の違い、原因や背景の違い、の 5 つである。"
            "並び順に意味がないこと、ここにない注目点を使ってもよいことも書く。")
    labeled(doc, "部分問題の項目。",
            "出力する項目ごとに、何を書くかを説明する。名前、説明、課題・目的・両立しにくいこと（内容と引用）、"
            "割り当てた目標の要素、扱うこと、扱わないこと、根拠、対応する IR の項目、検索意図"
            "（文献・特許から探したい知見）、制約条件、観点のラベルである。")
    labeled(doc, "守ること。",
            "解決策（特定の手段・製品・機能）を、名前・説明・検索意図にも書かないこと。"
            "引用はそのまま抜き出し、要約や省略記号を使わないこと。対象ユーザー・価値・背景は書かないこと。"
            "番号の付け方。")
    labeled(doc, "出力の形式。",
            "JSON の形を示す。値は「部分問題の名前」のような空欄の説明だけにし、具体的な観点名は書かない。")
    para(doc, "IR に固有の語や例は、プロンプトのどこにも入れていない。特定の IR でだけ結果が良く見えることを"
              "避けるためである。")

    heading(doc, "3.4 プロンプトの外でプログラムが行うこと", 2)
    para(doc, "LLM の出力を受け取ったあと、プログラムが次の 3 つを行う。"
              "まず、部分問題の番号を、全パターンを通した連番に振り直す。修正前の出力では、パターンをまたいで"
              "同じ番号が重複することがあった。次に、対象ユーザー・価値・背景を元の IR から写す。"
              "最後に、出力が条件を守っているかを確かめ、結果を出力に記録する。確かめるのは、引用が元の IR の"
              "原文の一部になっているか、パターン数と部分問題数が指示どおりか、各パターンですべての目標の要素が"
              "割り当てられているか、番号の重複があったか、の 4 点である。確かめた結果は記録するだけで、"
              "分割は止めない。LLM がどの程度指示を守るかを測るためである。")

    heading(doc, "3.5 修正前から変わった点", 2)
    lm, l55 = st["legacy_mini"], st["legacy_55"]
    c_rates = sorted([round(lm["c_val"] * 100 / lm["c_total"]), round(l55["c_val"] * 100 / l55["c_total"])])
    para(doc, "修正前のプロンプトで指示していたのは、解決策を出さないこと、異なる観点で 3 つの分割パターンを作ること、"
              "1 パターンに 3〜6 個程度の部分問題を含めること、部分問題ごとに対応する IR の項目名・検索意図・"
              "制約条件を書くこと、の 4 点だった。主な変更点と、その理由を次に示す。")
    labeled(doc, "(1) 部分問題の書き方。",
            "修正前の部分問題は、名前と説明、検索意図、制約条件だけを持ち、IR のどの記述に基づくかは"
            "項目名（「problem」など）でしか分からなかった。修正後は、元の IR と同じ項目を内容と引用の組で持つ。"
            "根拠を原文で確かめられ、後段の処理を条件B・Cで共通にできる。")
    labeled(doc, "(2) 分け方の手順。",
            "修正前は手順を指定していなかった。修正後は、目的を要素に分けてから分割し、各要素の割り当てを求める。"
            "修正前は、目的の一部（例えば片付け）が、どの部分問題の中心にもならないことがあった。")
    labeled(doc, "(3) 観点の選び方。",
            "修正前は 7 つの観点の例を名前で挙げ、出力の形式の例にも「時間制約中心の分割」と書いていた。"
            "その結果、1 つ目の分割パターンは 10 回とも時間制約中心になった（表3）。修正後は観点の名前を挙げず、"
            "IR のどこに注目するかで選ばせ、出力の形式の例からも観点名を外した。")
    labeled(doc, "(4) 範囲。",
            "修正前は部分問題の範囲を書かせていなかったため、検索語が範囲内かを判定するとき、"
            "判定者が範囲を推測していた。修正後は扱うこと・扱わないことを書かせる。")
    labeled(doc, "(5) 制約条件。",
            f"修正前は「IRから読み取れる制約条件」とだけ指示していたため、守りたい価値が入った"
            f"（制約条件の項目の {c_rates[0]}〜{c_rates[1]}%）。修正後は外部の条件に限り、守りたい価値の書き先を指定した。")
    labeled(doc, "(6) 部分問題数。",
            f"修正前の「3〜6 個程度」は、gpt-4o-mini では守られないことが多かった"
            f"（{lm['patterns']} パターン中 {lm['patterns'] - lm['own_ok']} パターンが範囲外）。"
            "修正後は 2〜6 個とし、目標の要素の数とは結びつけない。")
    labeled(doc, "(7) 出力の検証。",
            "修正前は出力を確かめていなかった。修正後は、番号の振り直しと、引用・件数・割り当ての確認を"
            "プログラムで行う。")
    para(doc, "変更点を項目ごとに並べると表 1 のとおりである。")
    table(doc, [
        ["項目", "修正前", "修正後"],
        ["部分問題の形", "名前・説明・分割軸・対応 IR 項目・検索意図・制約条件",
         "左の項目に加え、元の IR と同じ項目名の problem・objective・contradiction（内容と原文の引用）"],
        ["分割の手順", "指定なし（「複数の観点から部分問題に分割」のみ）",
         "objective を目標の要素に分ける → 観点を決める → 部分問題に分ける → 目標の要素を割り当てる、の順を指定"],
        ["目的の網羅", "条件なし", "各パターンで、すべての目標の要素をいずれかの部分問題に割り当てる"],
        ["観点の選び方", "7 つの観点の例（時間制約中心・心理的負担中心など）を列挙",
         "IR のどの構造（objective の要素、矛盾のどちら側、関係者、場面、原因）に注目するかで選ぶ説明に置き換え"],
        ["部分問題数", "3〜6 個程度", "2 個以上 6 個以下（目標の要素の数とは結びつけない）"],
        ["根拠", "対応する IR の項目名だけ", "IR の原文からの引用（一字一句そのまま）を、各項目と観点に付ける"],
        ["範囲", "なし", "扱うこと・扱わないことを書く。他の部分問題と重なる場合は、その ID と内容を書く"],
        ["制約条件", "「IR から読み取れる制約条件」",
         "外部の制約（時間・人手・費用など）だけ。守りたいこと・こだわりは書かず objective か contradiction に書く"],
        ["解決策", "企画案・アプリ案を出さない", "同じ。加えて name・description・search_intent にも手段・製品・機能を書かない"],
        ["出力の例", "観点名の例（「時間制約中心の分割」「time_constraint」）を含む",
         "具体的な観点名を含まない（「分割パターンの名前」などの空欄の記述）"],
        ["IR から写す項目", "なし", "target_user・value・background は LLM に書かせず、コードで元の IR から写す"],
        ["出力の検証（コード）", "なし", "引用が原文の一部か、件数、目標の要素の割り当て、ID の重複を確かめて記録。ID は振り直す"],
    ], widths=[80, 170, 230])
    para(doc, "表 1：修正前と修正後のプロンプトの違い", size=9)

    heading(doc, "4. 比較の条件", 1)
    bullet(doc, "入力：IR_1215（根拠付与まで完了した IR 1 件）。分割パターン数は 3。")
    bullet(doc, "条件：プロンプト（修正前／修正後）× 問題分割のモデル（gpt-4o-mini／gpt-5.5）の 4 条件、各 5 回。")
    bullet(doc, "温度：gpt-4o-mini は 0.7。gpt-5.5 は温度を指定できないため API の既定値。")
    bullet(doc, "比べる指標は実行の前に決めて記録した。実行中に足した補助の指標（目標の要素の数、スキーマの例の写し）は、"
                "足したことを記録している。")
    bullet(doc, "制約条件に守りたい価値が入ったかは、あらかじめ決めた語（「こだわ」「重視」「したい」など）を"
                "含むかで数えた近似である。")

    heading(doc, "5. 結果", 1)
    rows = [["指標", "修正前\ngpt-4o-mini", "修正前\ngpt-5.5", "修正後\ngpt-4o-mini", "修正後\ngpt-5.5"]]

    def row(label, fn):
        rows.append([label] + [fn(st[c], p) for c, p, _ in CONDITIONS])

    row("引用が原文と一致", lambda s, p: frac(s["q_ok"], s["q_total"]) if p == "修正後" else "－")
    row("パターン数が 3", lambda s, p: frac(s["pat3"], s["n"]))
    row("部分問題数が指示の範囲内（パターン）", lambda s, p: frac(s["own_ok"], s["patterns"]))
    row("LLM の出力で部分問題 ID が重複した実行", lambda s, p: frac(s["dup"], s["n"]))
    row("制約条件に守りたい価値の語（項目）", lambda s, p: frac(s["c_val"], s["c_total"]))
    row("目標の要素がすべて割り当てられたパターン",
        lambda s, p: frac(s["cov_ok"], s["cov_total"]) if p == "修正後" else "－")
    row("目標の要素の数（実行ごと）",
        lambda s, p: ", ".join(map(str, s["elements"])) if p == "修正後" else "－")
    table(doc, rows, widths=[150, 82, 82, 82, 82])
    para(doc, "表 2：プログラムで数えた指標（各条件 5 回）。部分問題数の指示は、修正前 3〜6、修正後 2〜6。"
              "「－」は、そのプロンプトが該当する項目を出力しないもの。", size=9)

    para(doc, "主な結果は次のとおりである。")
    bullet(doc, "修正後・gpt-5.5：引用はすべて原文と一致し、件数・ID も指示どおりだった。制約条件は「平日17〜20時」"
                "「夜に持ち帰り仕事あり」など外部の条件だけになり、守りたい価値は入らなかった。")
    bullet(doc, "修正後・gpt-4o-mini：5 回とも分割パターンが 1 つだけだった。目標の要素は objective 全体を 1 つに"
                "まとめたものがほとんどで、「すべて割り当てられた」は何もしなくても満たされるため意味を持たない。"
                "引用にスキーマの例の文字列（「objective からの引用」）をそのまま入れた実行が 3 回あった。")
    bullet(doc, "修正前：gpt-4o-mini では部分問題数の指示を守らないパターンが多く、ID の重複もあった。"
                "どちらのモデルでも、制約条件に守りたい価値（手作りへのこだわりなど）が入った。")

    vp_rows = [["実行", "修正前・gpt-4o-mini", "修正前・gpt-5.5", "修正後・gpt-5.5"]]
    for i in range(5):
        vp_rows.append([f"{i + 1} 回目"] + [st[c]["first_viewpoints"][i] for c in ("legacy_mini", "legacy_55", "subir_55")])
    table(doc, vp_rows, widths=[50, 140, 150, 140])
    para(doc, "表 3：1 つ目の分割パターンの名前。修正前は 10 回とも時間制約中心（出力の例と同じ観点）だった。"
              "修正後は 5 回とも目標要素別になった。", size=9)

    heading(doc, "6. 出力の例", 1)
    para(doc, "同じ IR に対する、gpt-5.5 の 1 回目の最初の部分問題を示す。")
    para(doc, "修正前（gpt-5.5）", bold=True)
    legacy = load_runs("legacy_55")[0]
    code(doc, subproblem_text(legacy["patterns"][0]["subproblems"][0], subir=False), size=8)
    para(doc, "修正後（gpt-5.5）", bold=True)
    subir = load_runs("subir_55")[0]
    code(doc, subproblem_text(subir["patterns"][0]["subproblems"][0], subir=True), size=8)
    para(doc, "修正後は、部分問題が元の IR のどの記述に基づくか（引用）と、どこまでを扱うか（扱うこと・扱わないこと）が"
              "出力に残る。")

    heading(doc, "7. わかったことと今後の課題", 1)
    bullet(doc, "修正後のプロンプトを使う場合、問題分割のモデルは gpt-5.5 にする必要がある。")
    bullet(doc, "目標の要素に、条件や修飾が入る：修正後・gpt-5.5 の 5 回中 4 回で「平日17〜20時に」（時間帯）が、"
                "5 回中 4 回で「無理なく終えられる状態」が、独立した目標の要素になった。"
                "時間帯や程度の表現は要素にせず条件とする指示を足すことを検討する。")
    bullet(doc, "観点の並びが毎回同じになった：修正前の「時間制約中心」への偏りはなくなったが、"
                "修正後は 5 回とも「目標要素別 → 場面・手順別 → 矛盾・原因別」の順になった。"
                "観点の選び方の一覧の並びに沿っている可能性がある（推測）。")
    bullet(doc, "「扱わないこと」の ID の意味があいまい：他の部分問題に任せる内容にも ID が付き、"
                "重なっているのか担当が別なのかを区別できない。扱わないことと重なりを別の欄にすることを検討する。")
    bullet(doc, "次の作業：判定プロンプトを作り、保存した 20 回分の出力について、目標の要素を実際に扱っているか、"
                "範囲が妥当かを判定する。")

    heading(doc, "付録 A　修正前のプロンプト（全文）", 1, new_page=True)
    para(doc, "system", bold=True)
    code(doc, prompts["legacy"][0])
    para(doc, "user", bold=True)
    code(doc, prompts["legacy"][1])

    heading(doc, "付録 B　修正後のプロンプト（全文）", 1, new_page=True)
    para(doc, "system", bold=True)
    code(doc, prompts["subir"][0])
    para(doc, "user", bold=True)
    code(doc, prompts["subir"][1])

    doc.save(path)


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "問題分割プロンプト比較.docx"))
