"""
problem_decomposer_v2.py
========================
問題分割プロンプトの第2版（prompt_version="v2"，2026-10-19〜）。

第1版（problem_decomposer.py の subir）で残った 6 つの問題に対応する変更を，
変更点ごとのフラグ（V2Flags）で切り替えられるようにしたもの。
各フラグは，プロンプトの節だけでなく，処理の構成・出力スキーマ・検証規則も合わせて切り替える。
すべてのフラグを無効にすると，第1版と同じ処理構成・プロンプト文字列・出力スキーマになる
（tests/test_decomposer_v2.py で確かめる）。第1版のコード（problem_decomposer.py）は変更せず，
共通の処理（IR の整形・部分問題の正規化・ID の振り直し・項目の引き継ぎ）は import して使う。

    C1a 目標の要素の取り出しを別の LLM 呼び出しに分ける（呼び出しが 2 回になる）
    C1b 目標の要素の定義と達成条件（conditions）を導入する
    C2  「扱わないこと」（scope_out，ID なし）と「重なり」（overlaps）を分ける
    C3  パターンごとに分け方の基準と，他のパターンとの違いを書かせる
    C4  通常の部分問題と統合課題（subproblem_type）を区別する
    C5  部分問題の contradiction を，元の IR の contradiction の文の引用だけにする
    C6  linked_ir_items を LLM に書かせず，引用の組 {ir_item, quote} からプログラムで決める
    C7  （C1a のとき）1 回目の出力の目標の要素を，箇条書きにせず JSON のまま 2 回目の入力に入れる
        （2026-10-21 追加。1 回目の出力と 2 回目の入力で形式がそろっていなかったため。
        引用 quotes も渡す。無効にすると，提出済みの第2版と同じ箇条書き・引用なしの入力になる）
    IRW （C1a のとき）IR のレコード全体を JSON のまま渡し，情報を追加した IR 全体を出力させる
        （設計の中心となる考え方 15，案B，2026-10-26 決定）。呼び出し 1 は objective_card に
        objective_elements を，呼び出し 2 は最上位に problem_decomposition を追加する。
        出力が受け取った IR を一字一句写しているかをコードで照合し（ir_passthrough），
        一致しなければ再試行し，それでも一致しなければエラーで終了する。C5 の contradiction の文の一覧は，
        呼び出し 1 の後にコードが objective_card.contradiction_sentences として IR に追加してから
        呼び出し 2 に渡す（LLM の入力は IR だけとする。2026-10-26 改訂）。後処理の結果も
        problem_decomposition に入れ，divergence_log に記録する。C7 はこの方式に吸収する
        （IRW が有効なときは C7 を使わない。目標の要素は IR の中で渡るため）。
        提出済みの第2版を再現するには IRW と C7 を無効にする（--v2-disable IRW,C7）

依存関係と統合の条件（dependencies・integration_conditions）は第3版で扱うので，ここには入れない。
"""

from __future__ import annotations

import copy
import json
from dataclasses import asdict, dataclass, fields, replace
from typing import Any, Dict, List, Optional, Tuple

from config import AppConfig
from ir_passthrough import (
    IRCopyError,
    append_divergence_log,
    divergence_log_entry,
    json_kind,
    new_copy_check,
    now,
    run_ir_call,
)
from ir_loader import normalize_objective_card
from llm_client import LLMError, chat_json
from models import (
    IR_ANALYSIS_NOTE,
    DecompositionPattern,
    DecompositionPatternV2,
    IREvidence,
    ObjectiveCard,
    OverlapItem,
    ProblemDecompositionResult,
    ProblemDecompositionResultV2,
    QuoteSource,
    SubProblem,
    SubProblemV2,
)
from problem_decomposer import (
    MAX_SUBPROBLEMS,
    MIN_SUBPROBLEMS,
    ProblemDecompositionError,
    _as_str_list,
    _format_ir,
    _parse_subproblem,
    _squash,
    inherit_ir_fields,
    load_decomposition_json,
    renumber_ids,
)


PROMPT_VERSION = "v2"
FLAG_NAMES = ("C1a", "C1b", "C2", "C3", "C4", "C5", "C6", "C7", "IRW")
# 統合課題は 1 パターンに最大 1 つ（C4）
MAX_INTEGRATION = 1
# C6 で linked_ir_items を並べる順（IR の項目順）
IR_ITEM_ORDER = ("target_user", "problem", "contradiction", "objective", "value", "background", "extras")
# IRW: divergence_log の処理名と，IR(v2) の problem_decomposition.ir_analysis に書く目標の要素の場所
PROCESS_GOALS = "problem_decomposition/goal_elements"
PROCESS_DECOMPOSITION = "problem_decomposition/decomposition"
PROCESS_POSTPROCESS = "problem_decomposition/postprocess"
OBJECTIVE_ELEMENTS_PATH = "objective_card.objective_elements"
# IRW: C5 の文の一覧の場所（呼び出し 2 の前にコードが追加する）
PROCESS_SENTENCES = "problem_decomposition/contradiction_sentences"
SENTENCES_PATH = "objective_card.contradiction_sentences"


@dataclass
class V2Flags:
    """第2版の変更点ごとのフラグ。既定はすべて有効。"""

    c1a: bool = True
    c1b: bool = True
    c2: bool = True
    c3: bool = True
    c4: bool = True
    c5: bool = True
    c6: bool = True
    c7: bool = True
    irw: bool = True

    @classmethod
    def all_off(cls) -> "V2Flags":
        return cls(**{f.name: False for f in fields(cls)})

    @classmethod
    def from_disabled(cls, disabled: List[str]) -> "V2Flags":
        """無効にする変更点の名前（C1a など。大文字小文字は問わない）からフラグを作る。"""
        flags = cls()
        known = {n.lower(): n for n in FLAG_NAMES}
        for name in disabled:
            key = name.strip().lower()
            if not key:
                continue
            if key not in known:
                raise ProblemDecompositionError(
                    f"不明な変更点です: {name}（候補: {', '.join(FLAG_NAMES)}）")
            setattr(flags, key, False)
        return flags

    def to_dict(self) -> Dict[str, bool]:
        return asdict(self)


# --------------------------------------------------------------------------- #
# IR の補助
# --------------------------------------------------------------------------- #
def split_sentences(text: str) -> List[str]:
    """文章を句点（。）で文に分ける。句点は文の側に残す。"""
    sentences: List[str] = []
    buf = ""
    for ch in str(text):
        buf += ch
        if ch == "。":
            if buf.strip():
                sentences.append(buf.strip())
            buf = ""
    if buf.strip():
        sentences.append(buf.strip())
    return sentences


def _sentence_key(text: str) -> str:
    """文の照合用の値（空白を除き，末尾の句点を除く）。"""
    return _squash(text).rstrip("。")


def _item_parts(card: ObjectiveCard) -> Dict[str, Tuple[str, str]]:
    """IR の項目名ごとの（本文, 根拠の記述）。照合用に空白を除いてある。"""
    expl = card.all_explanations()
    return {
        "target_user": (_squash(card.target_user), _squash("".join(expl.get("target_user", [])))),
        "problem": (_squash(card.problem), _squash("".join(expl.get("problem", [])))),
        "contradiction": (_squash(card.contradiction),
                          _squash("".join(expl.get("contradiction", [])))),
        "objective": (_squash(card.objective), _squash("".join(expl.get("objective", [])))),
        "value": (_squash(card.value), _squash("".join(expl.get("value", [])))),
        "background": (_squash(card.background), ""),
        "extras": (_squash("".join(card.extras)), ""),
    }


def locate_quote(card: ObjectiveCard, ir_item: str, quote: str, where: str = "") -> QuoteSource:
    """引用を，指定された IR 項目の本文と根拠の記述で照合する（C6）。

    規則（experiments/decomposer_v2/PLAN.md にも記載）:
      * 指定した項目の本文に含まれる → status=ok, location=text
      * 本文になく根拠の記述に含まれる → status=ok, location=explanation
      * 指定した項目に含まれない（または項目名が不明）→ status=ng。自動では修正せず，
        linked_ir_items の導出に使わない。他の項目で見つかれば found_in に記録する
      * 指定した項目のほかにも同じ文字列を含む項目があれば also_in に記録する
        （指定した項目を採用する）
    照合は空白・改行を除いた部分文字列で行う。
    """
    parts = _item_parts(card)
    q = _squash(quote)
    containing = [k for k, (t, e) in parts.items() if q and (q in t or q in e)]
    src = QuoteSource(where=where, ir_item=ir_item, quote=quote)
    if q and ir_item in parts:
        text, expl = parts[ir_item]
        if q in text:
            src.location = "text"
        elif q in expl:
            src.location = "explanation"
    if src.location:
        src.status = "ok"
        src.also_in = [k for k in containing if k != ir_item]
    else:
        src.status = "ng"
        src.found_in = containing
    return src


# --------------------------------------------------------------------------- #
# プロンプト
# --------------------------------------------------------------------------- #
SYSTEM_V1 = (
    "あなたはソフトウェア企画支援における問題分割AIエージェントです。"
    "あなたの役割は，IR（利用者の問題意識を構造化したもの）を，"
    "後続の文献・特許の調査の単位となる部分問題に分けることです。"
    "部分問題はそれぞれ，元のIRと同じ項目（problem・objective・contradiction）を持つ"
    "小さなIRとして書きます。アイデアや解決策は出しません。"
    "出力は指定されたJSON形式のみとし，説明文やMarkdownは出力しないでください。"
)

SYSTEM_GOALS = (
    "あなたはソフトウェア企画支援における問題分割AIエージェントです。"
    "この依頼では，IR（利用者の問題意識を構造化したもの）の objective から，"
    "目標の要素を取り出すことだけを行います。"
    "部分問題への分割，アイデアや解決策は出しません。"
    "出力は指定されたJSON形式のみとし，説明文やMarkdownは出力しないでください。"
)

# C1b: 目標の要素の定義。例は IR_1215 と関係のない架空の分野で，文の形も変えてある
# （「〜を終えられる状態」で終わらない文）。tests で IR_1215 の語が入っていないことを確かめる
GOAL_DEFINITION = """# 目標の要素の定義
- 目標の要素は，独立して達成できたかを判断できる状態・成果です。「何をどうする」「何がどうなる」が読み取れるものにしてください。
- 次の表現は，単独の目標の要素にしないでください。関係する目標の要素の達成条件（conditions）として持たせてください。
  - 時間帯・期間・数量・回数・場所・対象の限定
  - 程度や様子だけの表現
  - 「〜できる状態」「〜できる体制」のような，それだけでは中身のない表現
- 程度や様子の表現は削除せず，関係する目標の要素の質として，その要素の達成条件に残してください。
- 1つの表現が複数の目標の要素に関係する場合は，関係する目標の要素それぞれの達成条件に書いてください。
- 各目標の要素には，ID（G1, G2, …），内容（content），達成条件（conditions。なければ空配列），
  objective の原文からの引用（quotes。内容と達成条件の根拠となる部分。1つ以上）を書いてください。
- 出力する前に，各目標の要素について次の2点を確かめ，満たさないものは分け方を直してください。
  - その目標の要素だけを読んで，何を実現したいかが分かるか
  - 達成条件と合わせて，達成できたかを評価できるか

例（IRとは関係のない架空の例です。考え方だけを示すもので，表現をまねる必要はありません）
objective:「部品の発注書が発注日の翌営業日までに仕入れ先へ届き，検品の記録を担当者全員が確実に参照できる体制」
- G1 内容: 部品の発注書が仕入れ先へ届く ／ 達成条件: 発注日の翌営業日までに
- G2 内容: 担当者が検品の記録を参照する ／ 達成条件: 担当者全員が，確実に
- 「〜できる体制」は，それだけでは中身がないので，単独の目標の要素にしません。
- 「翌営業日までに」（期間）・「担当者全員」（対象の限定）・「確実に」（様子）も，単独の目標の要素にしません。
"""

PATTERN_DIFFERENCE = """# 分割パターンどうしの違い
- 目標の要素の割り当ては，分割パターンごとに満たしてください（各パターンの中で，すべての目標の要素を割り当てます）。
- 各分割パターンに，分け方の基準（division_basis）を書いてください。何の違いによって部分問題を分けたか（原因・範囲・場面など）を1文で書きます。
- 各分割パターンに，他の分割パターンとの実質的な違い（difference_from_others）を書いてください。
  部分問題の名前の違いではなく，部分問題が扱う原因・範囲・場面などがどう違うかを，相手のパターンの ID を挙げて書きます。
- 部分問題の名前や順番だけが違い，扱う内容が他のパターンとほぼ同じになる分割パターンは作らないでください。
"""

INTEGRATION_RULES = f"""# 統合課題
- 元のIRをほぼ言い換えただけの部分問題（IRの problem・objective・contradiction の全体をそのまま扱うもの）は作らないでください。
- 部分問題には種類（subproblem_type）を書いてください。"regular"（通常の部分問題）または "integration"（統合課題）です。
- 統合課題は，同じ分割パターンの通常の部分問題どうしの間にある，具体的な両立・調整の問題だけを対象にします。
  次のものは統合課題にしないでください。
  - 通常の部分問題の目標を並べただけのもの
  - 元のIRの全体を言い換えただけのもの
- 統合課題は必須ではありません。元のIRの contradiction に根拠がある場合だけ，1つの分割パターンに最大{MAX_INTEGRATION}つ作ってください。
- 統合課題には，調整が必要な通常の部分問題の ID（related_subproblem_ids。2つ以上）と，
  根拠となる contradiction の原文の引用（contradiction の quotes）を必ず書いてください。
  related_subproblem_ids は調整の根拠を示すためのもので，処理の順序や依存関係を表すものではありません。
- 統合課題にも，ir_evidence にIRの原文からの引用を書いてください。
- 目標の要素の割り当ての確認では，統合課題を数えません（通常の部分問題だけで，すべての目標の要素を割り当ててください）。
"""


def _format_goal_elements(elements: List[Dict[str, Any]], c1b: bool, c7: bool = False) -> str:
    """C1a: 1 回目の呼び出しで取り出した目標の要素を，2 回目の入力として整形する。

    C7 では，1 回目の出力と同じ形の JSON（{"objective_elements": [...]}）を，項目を省かずに入れる。
    """
    lines = ["# 目標の要素（objective から取り出したもの）"]
    if c7:
        lines.append(json.dumps({"objective_elements": elements}, ensure_ascii=False, indent=2))
        return "\n".join(lines)
    for el in elements:
        if c1b:
            lines.append(f"- {el.get('id', '')}: {el.get('content', '')}")
            conds = el.get("conditions") or []
            lines.append(f"  - 達成条件: {' / '.join(conds) if conds else '（なし）'}")
        else:
            lines.append(f"- {el.get('id', '')}: {el.get('element', '')}")
    return "\n".join(lines)


def _format_contradiction_sentences(card: ObjectiveCard) -> str:
    """C5: 元の IR の contradiction を文に分けた一覧。"""
    lines = ["# contradiction の文"]
    for i, s in enumerate(split_sentences(card.contradiction), start=1):
        lines.append(f"- 文{i}: {s}")
    return "\n".join(lines)


def _format_ir_json(ir_record: Dict[str, Any]) -> str:
    """IRW: IR のレコード全体を，加工せずに JSON の文字列にする。"""
    return json.dumps(ir_record, ensure_ascii=False, indent=2)


def _require_ir_record(flags: V2Flags, ir_record: Optional[Dict[str, Any]]) -> None:
    if flags.irw and ir_record is None:
        raise ProblemDecompositionError(
            "IRW では IR のレコード全体（ir_record）が必要です。"
            "IRW を使わない場合は --v2-disable IRW を指定してください。")


IR_COPY_RULE = ("- 入力IRの JSON を，一字一句変えずにすべて出力してください。"
                "値の書き換え・項目の削除・並べ替え・要約はしないでください。")


def _element_schema(c1b: bool) -> str:
    if c1b:
        return ('{"id": "G1", "content": "目標の要素の内容", "conditions": ["達成条件"], '
                '"quotes": ["objective からの引用"]}')
    return '{"id": "G1", "element": "目標の要素", "quote": "objective からの引用"}'


def build_goal_prompt(card: ObjectiveCard, flags: V2Flags,
                      ir_record: Optional[Dict[str, Any]] = None) -> Tuple[str, str]:
    """C1a: 1 回目の呼び出し（目標の要素の取り出し）の system / user プロンプト。

    IRW では，入力IR を ir_record（レコード全体）の JSON にし，IR 全体に objective_elements を
    追加して出力させる。IRW が無効なら ir_record は使わない（文字列は IRW 追加前と同じ）。
    """
    _require_ir_record(flags, ir_record)
    if flags.c1b:
        step = ("1. objective を読み，目標の要素に分けてください。分け方は「目標の要素の定義」に従ってください。")
    else:
        step = ("1. objective を読み，並列に書かれている要素（達成したい状態の要素）に分けてください。\n"
                "   各要素に ID（G1, G2, …）を付け，objective の原文から該当する部分をそのまま引用してください。")
    quote_name = "quotes" if flags.c1b else "quote"
    ir_text = _format_ir_json(ir_record) if flags.irw else _format_ir(card)
    parts = [
        f"# 入力IR\n{ir_text}\n",
        "# 手順\n"
        f"{step}\n"
        "2. この依頼では，部分問題への分割は行いません。目標の要素の取り出しだけを行ってください。\n",
    ]
    if flags.c1b:
        parts.append(GOAL_DEFINITION)
    parts.append(
        "# 守ること\n"
        f"- 引用（{quote_name}）は，objective の原文から一字一句そのまま抜き出してください。"
        "要約・言い換え・省略記号（…）は使わないでください。\n"
        "- 企画案・アプリ案・解決策（特定の手段・製品・機能）を書かないでください。\n"
    )
    if flags.irw:
        parts.append(
            "# 出力の作り方\n"
            f"{IR_COPY_RULE}\n"
            "- そのうえで，objective_card の中に objective_elements を追加してください。"
            "追加するのはこの項目だけです。\n"
        )
        parts.append(
            "# 出力JSONスキーマ\n"
            "{\n"
            '  "（入力IRの最上位の項目）": "（入力IRと同じ値）",\n'
            '  "objective_card": {\n'
            '    "（入力IRの objective_card の項目）": "（入力IRと同じ値）",\n'
            '    "objective_elements": [\n'
            f"      {_element_schema(flags.c1b)}\n"
            "    ]\n"
            "  }\n"
            "}\n"
        )
    else:
        parts.append(
            "# 出力JSONスキーマ\n"
            "{\n"
            '  "objective_elements": [\n'
            f"    {_element_schema(flags.c1b)}\n"
            "  ]\n"
            "}\n"
        )
    parts.append("# 出力\n上記スキーマに従うJSONオブジェクトのみを出力してください。\n")
    return SYSTEM_GOALS, "\n".join(parts)


def build_decomposition_prompt(card: ObjectiveCard, num_patterns: int, flags: V2Flags,
                               goal_elements: Optional[List[Dict[str, Any]]] = None,
                               ir_record: Optional[Dict[str, Any]] = None
                               ) -> Tuple[str, str]:
    """問題分割の呼び出しの system / user プロンプト。

    すべてのフラグを無効にすると，第1版（problem_decomposer._build_prompt_subir）と
    同じ文字列になる。C1a が有効なときは，goal_elements（1 回目の出力）を入力に加える。
    IRW では，入力IR を ir_record（1 回目の出力の IR。objective_elements を含む）の JSON にし，
    「目標の要素」の節は入れない。IR 全体に problem_decomposition を追加して出力させる。
    """
    _require_ir_record(flags, ir_record)
    irw = flags.irw
    c1a, c1b, c2, c3, c4, c5, c6 = (flags.c1a, flags.c1b, flags.c2, flags.c3,
                                    flags.c4, flags.c5, flags.c6)
    if c1a and goal_elements is None:
        raise ProblemDecompositionError("C1a では目標の要素（1 回目の出力）が必要です。")

    # ---- 入力 ----
    head = f"# 入力IR\n{_format_ir_json(ir_record) if irw else _format_ir(card)}\n"
    if c5 and not irw:
        # IRW では，文の一覧は入力IRの objective_card.contradiction_sentences にある
        head += "\n" + _format_contradiction_sentences(card) + "\n"
    if c1a and not irw:
        head += "\n" + _format_goal_elements(goal_elements or [], c1b, flags.c7) + "\n"

    # ---- 手順 ----
    if c1a and irw:
        fields_text = ("ID・内容・達成条件・引用（id・content・conditions・quotes）" if c1b
                       else "ID・要素・引用（id・element・quote）")
        step1 = (f"1. 入力IRの {OBJECTIVE_ELEMENTS_PATH} は，objective から取り出した目標の要素です。"
                 f"{fields_text}を変えずに使ってください。\n"
                 "   目標の要素を足したり，まとめたり，分けたりしないでください。")
    elif c1a and flags.c7:
        fields_text = ("ID・内容・達成条件・引用（id・content・conditions・quotes）" if c1b
                       else "ID・要素・引用（id・element・quote）")
        step1 = ("1. 「目標の要素」は，objective から取り出したもの（JSON）です。"
                 f"{fields_text}を変えずに使ってください。\n"
                 "   目標の要素を足したり，まとめたり，分けたりしないでください。")
    elif c1a:
        step1 = ("1. 「目標の要素」は，objective から取り出したものです。ID・内容・達成条件を変えずに使ってください。\n"
                 "   目標の要素を足したり，まとめたり，分けたりしないでください。")
    elif c1b:
        step1 = ("1. objective を読み，目標の要素に分けてください。分け方は「目標の要素の定義」に従ってください。\n"
                 "   これは，部分問題に目標の要素を割り当てるための作業メモです（ir_analysis に書きます）。")
    else:
        step1 = ("1. objective を読み，並列に書かれている要素（達成したい状態の要素）に分けてください。\n"
                 "   各要素に ID（G1, G2, …）を付け，objective の原文から該当する部分をそのまま引用してください。\n"
                 "   これは，部分問題に目標の要素を割り当てるための作業メモです（ir_analysis に書きます）。")
    step2 = f"2. 分割の観点を {num_patterns} 個決めてください。観点の選び方は「観点の選び方」に従ってください。\n"
    if c6:
        step2 += "   観点ごとに，その観点を選んだ根拠となるIRの記述を，IRの項目名と組にしてそのまま引用してください。"
    else:
        step2 += "   観点ごとに，その観点を選んだ根拠となるIRの記述をそのまま引用してください。"
    if c3:
        step2 += ("\n   観点ごとに，分け方の基準と，他の分割パターンとの実質的な違いを書いてください"
                  "（「分割パターンどうしの違い」に従ってください）。")
    step3 = (f"3. 観点ごとに，IRを{MIN_SUBPROBLEMS}個以上{MAX_SUBPROBLEMS}個以下の部分問題に分けてください。"
             "これが1つの分割パターンになります。")
    if c4:
        step3 += "\n   ここで数えるのは通常の部分問題です。統合課題は「統合課題」に従い，この数とは別に作ります。"
    step4 = ("4. 各部分問題に，手順1の目標の要素を1つ以上割り当ててください。\n"
             "   1つの部分問題に複数の目標の要素を割り当ててもかまいません。\n")
    if c4:
        step4 += ("   1つの分割パターンの中で，すべての目標の要素が，いずれかの通常の部分問題に割り当てられるようにしてください"
                  "（統合課題への割り当ては数えません）。")
    else:
        step4 += "   1つの分割パターンの中で，すべての目標の要素が，いずれかの部分問題に割り当てられるようにしてください。"
    step5 = "5. 各部分問題を「部分問題の項目」に従って書いてください。"
    steps = "# 手順\n" + "\n".join([step1, step2, step3, step4, step5]) + "\n"

    viewpoints = """# 観点の選び方
観点は，IRの次のような構造のどれに注目するかで決めます。
IRの内容に合うものを選び，複数の分割パターンが同じ構造に偏らないようにしてください。
並び順に意味はありません。ここにない注目点を使ってもかまいません。
- objective のどの要素を中心に据えるか
- contradiction で両立しにくいもののうち，どちらの側から見るか
- 関わる人・役割の違い
- 問題が起きる場面・時間・手順の違い
- problem や explanations に書かれた原因・背景の違い
"""
    if irw:
        # JSON の入力には「explanations」という名前の節がないため，根拠の記述と言い換える
        viewpoints = viewpoints.replace("- problem や explanations に",
                                        "- problem や根拠の記述（各項目の explanation）に")

    # ---- 部分問題の項目 ----
    items: List[str] = ["# 部分問題の項目"]
    if c4:
        items.append('- subproblem_type: 部分問題の種類。"regular"（通常の部分問題）または "integration"（統合課題）')
    items += [
        "- name: 部分問題の名前",
        "- description: この部分問題で何を調べるか（1〜2文）",
        "- problem: 元のIRの problem のうち，この部分問題に関わる部分",
        "  - content: 部分問題に合わせて書いた内容",
        "  - quotes: その根拠として，元のIRの problem からそのまま引用した文字列（1つ以上）",
        "- objective: 元のIRの objective のうち，この部分問題に関わる部分（content と quotes。quotes は objective から引用）",
    ]
    if c5:
        items += [
            "- contradiction: 元のIRの contradiction のうち，この部分問題に関わる文（quotes だけを書きます）。",
            (f"  入力IRの {SENTENCES_PATH} から，関係する文を1文ずつ，そのまま選んで quotes に入れてください。"
             if irw else "  「contradiction の文」の一覧から，関係する文を1文ずつ，そのまま選んで quotes に入れてください。")
            + "文の途中を切り取らないでください。",
            "  関わる文がなければ，quotes を空配列にしてください。content は書きません（選んだ文をそのまま使います）。",
            "- contradiction_note: 選んだ文をこの部分問題に当てはめるのに解釈が必要な場合だけ，その解釈を書いてください"
            "（なければ空文字）。",
        ]
    else:
        items += [
            "- contradiction: 元のIRの contradiction のうち，この部分問題に関わる部分（content と quotes。quotes は contradiction から引用）。",
            "  関わる部分がなければ，content を空文字，quotes を空配列にしてください。",
        ]
    items.append("- goal_elements: 割り当てた目標の要素の ID（手順1の ID）")
    if c4:
        items.append("- related_subproblem_ids: 統合課題だけに書きます。調整が必要な通常の部分問題の ID（2つ以上）。"
                     "通常の部分問題では空配列にしてください。")
    items.append("- scope_in: この部分問題で扱うこと（短い句の箇条書き）")
    if c2:
        items += [
            "- scope_out: この部分問題で扱わないこと（短い句の箇条書き）。他の部分問題の ID は書かないでください。",
            "- overlaps: 同じ分割パターンの他の部分問題と，実際に両方で扱う内容だけを書いてください"
            "（相手の部分問題の ID と，両方で扱う内容）。",
            "  他の部分問題が扱うので，この部分問題では扱わない内容は，overlaps ではなく scope_out に書いてください。",
            "  重なりがなければ空配列にしてください。",
        ]
    else:
        items += [
            "- scope_out: この部分問題で扱わないこと（短い句の箇条書き）。",
            "  同じ分割パターンの他の部分問題と扱う内容が重なる場合は，重ねてかまいませんが，",
            "  重なる部分問題の ID と重なる内容を，ここに必ず書いてください。",
        ]
    if c6:
        items.append("- ir_evidence: この部分問題の根拠となるIRの記述（引用した記述が書かれているIRの項目名と，"
                     "原文からそのまま引用した文字列の組）")
    else:
        items.append("- ir_evidence: この部分問題の根拠となるIRの記述（IRの項目名と，原文からそのまま引用した文字列）")
        items.append("- linked_ir_items: この部分問題が対応するIRの項目名")
    items += [
        "- search_intent: この部分問題について，文献・特許からどのような知見を探したいか",
        "- constraints: IRに書かれている外部の制約（時間・人手・費用・場所・設備など）だけを書いてください。",
        "  利用者が守りたいこと・こだわり・重視していることは constraints に書かず，objective または contradiction に書いてください。",
        "- decomposition_axis: 観点を表す短い英語のラベル（小文字とアンダースコア）",
    ]
    items_text = "\n".join(items) + "\n"

    # ---- 守ること ----
    quote_targets: List[str] = []
    if not c1a:
        quote_targets.append("ir_analysis の quotes" if c1b else "ir_analysis の quote")
    quote_targets += ["problem・objective・contradiction の quotes", "ir_evidence の quote", "viewpoint_evidence"]
    rules = [
        "# 守ること",
        "- 企画案・アプリ案・解決策（特定の手段・製品・機能）を書かないでください。name・description・search_intent も同じです。",
        f"- 引用（{'，'.join(quote_targets)}）は，",
        "  IRの原文から一字一句そのまま抜き出してください。要約・言い換え・省略記号（…）は使わないでください。",
    ]
    if c5 and irw:
        rules.append(f"- contradiction の quotes には，{SENTENCES_PATH} の文を，句読点も含めてそのまま書いてください。")
    elif c5:
        rules.append("- contradiction の quotes には，「contradiction の文」の文を，句読点も含めてそのまま書いてください"
                     "（「文1」などの番号は書きません）。")
    if c6:
        rules += [
            "- ir_evidence と viewpoint_evidence の ir_item には，引用した記述が書かれているIRの項目名"
            "（target_user・problem・contradiction・objective・value・background のいずれか）を書いてください。",
            ("  根拠の記述（objective_card の各項目の explanation）から引用した場合は，"
             "その記述が属する項目名を書いてください。" if irw
             else "  explanations から引用した場合は，その記述が属する項目名を書いてください。"),
            "- linked_ir_items は書かないでください（引用からプログラムで決めます）。",
        ]
    rules += [
        ("- 部分問題には target_user・value・background を書かないでください（元のIRの値をそのまま使います）。"
         if irw else "- target_user・value・background は書かないでください（元のIRの値をそのまま使います）。"),
        "- pattern_id は DP-001 から，subproblem_id は全パターンを通して SP-001 から連番にしてください。",
    ]
    rules_text = "\n".join(rules) + "\n"

    # ---- 出力スキーマ ----
    s: List[str] = ["# 出力JSONスキーマ", "{"]
    if not c1a:
        s += [
            '  "ir_analysis": {',
            '    "objective_elements": [',
            f"      {_element_schema(c1b)}",
            "    ]",
            "  },",
        ]
    s += [
        '  "patterns": [',
        "    {",
        '      "pattern_id": "DP-001",',
        '      "pattern_name": "分割パターンの名前",',
        '      "viewpoint": "どの観点で分割したか",',
    ]
    if c6:
        s.append('      "viewpoint_evidence": [{"ir_item": "IRの項目名", "quote": "この観点を選んだ根拠となるIRの記述の引用"}],')
    else:
        s.append('      "viewpoint_evidence": ["この観点を選んだ根拠となるIRの記述の引用"],')
    s.append('      "reason": "なぜこの分割がIRに対して有効か",')
    if c3:
        s += [
            '      "division_basis": "分け方の基準",',
            '      "difference_from_others": "他の分割パターンとの実質的な違い",',
        ]
    s += [
        '      "subproblems": [',
        "        {",
        '          "subproblem_id": "SP-001",',
    ]
    if c4:
        s.append('          "subproblem_type": "regular",')
    s += [
        '          "name": "部分問題の名前",',
        '          "description": "この部分問題で何を調べるか",',
        '          "problem": {"content": "部分問題に合わせた内容", "quotes": ["problem からの引用"]},',
        '          "objective": {"content": "部分問題に合わせた内容", "quotes": ["objective からの引用"]},',
    ]
    if c5:
        s += [
            '          "contradiction": {"quotes": ["contradiction の文をそのまま"]},',
            '          "contradiction_note": "解釈が必要な場合だけ（なければ空文字）",',
        ]
    else:
        s.append('          "contradiction": {"content": "部分問題に合わせた内容（なければ空文字）", "quotes": ["contradiction からの引用"]},')
    s.append('          "goal_elements": ["G1"],')
    if c4:
        s.append('          "related_subproblem_ids": [],')
    s.append('          "scope_in": ["扱うこと"],')
    if c2:
        s += [
            '          "scope_out": ["扱わないこと"],',
            '          "overlaps": [{"subproblem_id": "SP-002", "content": "両方で扱う内容"}],',
        ]
    else:
        s += [
            '          "scope_out": [',
            '            {"content": "扱わないこと", "subproblem_ids": []},',
            '            {"content": "他の部分問題と重なる内容", "subproblem_ids": ["SP-002"]}',
            "          ],",
        ]
    s.append('          "ir_evidence": [{"ir_item": "IRの項目名", "quote": "原文からの引用"}],')
    if not c6:
        s.append('          "linked_ir_items": ["IRの項目名"],')
    s += [
        '          "search_intent": "文献・特許から探したい知見",',
        '          "constraints": ["IRに書かれた外部の制約"],',
        '          "decomposition_axis": "観点のラベル"',
        "        }",
        "      ]",
        "    }",
        "  ]",
        "}",
    ]
    if irw:
        # IR の写しの外側は項目名と型だけ。patterns の中身は IRW 前と同じ（2026-10-26 決定 A）
        body = ["  " + line for line in s[2:-1]]
        s = [s[0], "{",
             '  "（入力IRの最上位の項目）": "（入力IRと同じ値）",',
             '  "problem_decomposition": {'] + body + ["  }", "}"]
    schema_text = "\n".join(s) + "\n"

    howto: List[str] = []
    if irw:
        howto = ["# 出力の作り方", IR_COPY_RULE,
                 "- そのうえで，最上位に problem_decomposition を追加し，分割の結果をその中に書いてください。"
                 "追加するのはこの項目だけです。"]

    sections = [head, steps, viewpoints]
    if c1b and not c1a:
        sections.append(GOAL_DEFINITION)
    if c3:
        sections.append(PATTERN_DIFFERENCE)
    if c4:
        sections.append(INTEGRATION_RULES)
    sections += [items_text, rules_text]
    if howto:
        sections.append("\n".join(howto) + "\n")
    sections += [schema_text,
                 "# 出力\n上記スキーマに従うJSONオブジェクトのみを出力してください。\n"]
    return SYSTEM_V1, "\n".join(sections)


# --------------------------------------------------------------------------- #
# 正規化
# --------------------------------------------------------------------------- #
def _parse_elements(raw_list: Any, c1b: bool) -> List[Dict[str, Any]]:
    """目標の要素を正規化する。C1b では {id, content, conditions, quotes}，無効なら第1版の {id, element, quote}。"""
    elements: List[Dict[str, Any]] = []
    for raw in raw_list or []:
        if not isinstance(raw, dict):
            continue
        if c1b:
            elements.append({
                "id": str(raw.get("id") or "").strip(),
                "content": str(raw.get("content") or raw.get("element") or "").strip(),
                "conditions": _as_str_list(raw.get("conditions")),
                "quotes": _as_str_list(raw.get("quotes", raw.get("quote"))),
            })
        else:
            elements.append({
                "id": str(raw.get("id") or "").strip(),
                "element": str(raw.get("element") or "").strip(),
                "quote": str(raw.get("quote") or "").strip(),
            })
    return elements


def _as_overlaps(value: Any) -> List[OverlapItem]:
    if not isinstance(value, list):
        value = [value] if value else []
    out: List[OverlapItem] = []
    for raw in value:
        if not isinstance(raw, dict):
            continue
        sid = raw.get("subproblem_id")
        if sid is None and raw.get("subproblem_ids"):
            ids = _as_str_list(raw.get("subproblem_ids"))
            sid = ids[0] if ids else ""
        item = OverlapItem(subproblem_id=str(sid or "").strip(),
                           content=str(raw.get("content") or "").strip())
        if item.subproblem_id or item.content:
            out.append(item)
    return out


def _as_evidence_pairs(value: Any) -> List[IREvidence]:
    """viewpoint_evidence（C6）を {ir_item, quote} の組に正規化する。文字列だけの項目も受け付ける。"""
    if not isinstance(value, list):
        value = [value] if value else []
    out: List[IREvidence] = []
    for raw in value:
        if isinstance(raw, dict):
            ev = IREvidence(ir_item=str(raw.get("ir_item") or "").strip(),
                            quote=str(raw.get("quote") or "").strip())
        else:
            ev = IREvidence(quote=str(raw).strip())
        if ev.quote:
            out.append(ev)
    return out


def _to_v2(sp: SubProblem) -> SubProblemV2:
    return SubProblemV2(**{f.name: getattr(sp, f.name) for f in fields(SubProblem)})


def _parse_subproblem_v2(raw_sp: Dict[str, Any], p_index: int, s_index: int,
                         flags: V2Flags) -> Optional[SubProblemV2]:
    base = _parse_subproblem(raw_sp, pattern_index=p_index, subproblem_index=s_index)
    if base is None:
        return None
    sp = _to_v2(base)
    if flags.c4:
        t = str(raw_sp.get("subproblem_type") or "").strip().lower()
        sp.subproblem_type = t or "regular"
        sp.related_subproblem_ids = _as_str_list(raw_sp.get("related_subproblem_ids"))
    if flags.c2:
        sp.overlaps = _as_overlaps(raw_sp.get("overlaps"))
    if flags.c5:
        sp.contradiction_note = str(raw_sp.get("contradiction_note") or "").strip()
    if flags.c6 and isinstance(raw_sp.get("quote_sources"), list):
        # 保存済みの分割結果を読み込む場合
        sp.quote_sources = [QuoteSource(**{k: v for k, v in q.items()
                                           if k in {f.name for f in fields(QuoteSource)}})
                            for q in raw_sp["quote_sources"] if isinstance(q, dict)]
    return sp


def _parse_decomposition_v2(data: Any, flags: V2Flags, generator_mode: str,
                            goal_elements: Optional[List[Dict[str, Any]]] = None
                            ) -> ProblemDecompositionResultV2:
    """LLM 出力（または保存済みの分割結果）を ProblemDecompositionResultV2 に変換する。

    構造は第1版の _parse_decomposition と同じ。C1a では ir_analysis を 1 回目の出力から作る。
    """
    if not isinstance(data, dict):
        raise ProblemDecompositionError("問題分割AIエージェントの出力がJSONオブジェクトではありません。")
    raw_patterns = data.get("patterns", [])
    if not isinstance(raw_patterns, list):
        raise ProblemDecompositionError("問題分割AIエージェントの出力に patterns 配列がありません。")

    patterns: List[DecompositionPattern] = []
    for p_index, raw_p in enumerate(raw_patterns, start=1):
        if not isinstance(raw_p, dict):
            continue
        raw_sps = raw_p.get("subproblems", [])
        if not isinstance(raw_sps, list):
            raw_sps = []
        sps = []
        for s_index, raw_sp in enumerate(raw_sps, start=1):
            if not isinstance(raw_sp, dict):
                continue
            sp = _parse_subproblem_v2(raw_sp, p_index, s_index, flags)
            if sp is not None:
                sps.append(sp)
        if not sps:
            continue
        pattern = DecompositionPatternV2(
            pattern_id=str(raw_p.get("pattern_id") or f"DP-{p_index:03d}").strip(),
            pattern_name=str(raw_p.get("pattern_name", "")).strip(),
            viewpoint=str(raw_p.get("viewpoint", "")).strip(),
            reason=str(raw_p.get("reason", "")).strip(),
            subproblems=sps,
        )
        if flags.c6:
            pattern.viewpoint_evidence_items = _as_evidence_pairs(raw_p.get("viewpoint_evidence"))
            pattern.viewpoint_evidence = [ev.quote for ev in pattern.viewpoint_evidence_items]
        else:
            pattern.viewpoint_evidence = _as_str_list(raw_p.get("viewpoint_evidence"))
        if flags.c3:
            pattern.division_basis = str(raw_p.get("division_basis") or "").strip()
            pattern.difference_from_others = str(raw_p.get("difference_from_others") or "").strip()
        patterns.append(pattern)

    if not patterns:
        raise ProblemDecompositionError("問題分割AIエージェントの出力から有効な分割パターンを取得できませんでした。")

    ir_analysis: Dict[str, Any] = {}
    if goal_elements is not None:
        ir_analysis = {"note": IR_ANALYSIS_NOTE, "objective_elements": goal_elements}
    else:
        raw_analysis = data.get("ir_analysis")
        if isinstance(raw_analysis, dict) and raw_analysis.get("objective_elements"):
            ir_analysis = {"note": IR_ANALYSIS_NOTE,
                           "objective_elements": _parse_elements(raw_analysis.get("objective_elements"),
                                                                 flags.c1b)}
    return ProblemDecompositionResultV2(patterns=patterns, generator_mode=generator_mode,
                                        ir_analysis=ir_analysis, flags=flags.to_dict())


# --------------------------------------------------------------------------- #
# ID の振り直し・C5 / C6 の後処理
# --------------------------------------------------------------------------- #
def renumber_ids_v2(result: ProblemDecompositionResult) -> Dict[str, Any]:
    """第1版の renumber_ids を行い，overlaps と related_subproblem_ids も同じ対応で付け替える。"""
    old_ids = [[sp.subproblem_id for sp in p.subproblems] for p in result.patterns]
    report = renumber_ids(result)
    for pattern, olds in zip(result.patterns, old_ids):
        mapping: Dict[str, str] = {}
        for old, sp in zip(olds, pattern.subproblems):
            mapping.setdefault(old, sp.subproblem_id)
        for sp in pattern.subproblems:
            if isinstance(sp, SubProblemV2):
                for ov in sp.overlaps:
                    ov.subproblem_id = mapping.get(ov.subproblem_id, ov.subproblem_id)
                sp.related_subproblem_ids = [mapping.get(i, i) for i in sp.related_subproblem_ids]
    return report


def apply_contradiction_quotes(result: ProblemDecompositionResult) -> None:
    """C5: 部分問題の contradiction の内容を，選んだ文をつないだものにする（LLM には書かせない）。"""
    for pattern in result.patterns:
        for sp in pattern.subproblems:
            sp.contradiction.content = "".join(sp.contradiction.quotes)


def derive_linked_ir_items(result: ProblemDecompositionResult, card: ObjectiveCard) -> None:
    """C6: 引用の組から quote_sources を作り，linked_ir_items をプログラムで決める。

    problem・objective・contradiction の quotes は，項目名から引用元が決まるので，
    コードがその項目名と組にする。ir_evidence は LLM が書いた項目名を使う。
    status=ok の引用の項目名だけを，IR の項目順に並べて linked_ir_items にする。
    """
    for pattern in result.patterns:
        for sp in pattern.subproblems:
            label = f"{pattern.pattern_id}/{sp.subproblem_id}"
            sources: List[QuoteSource] = []
            for name in ("problem", "objective", "contradiction"):
                for i, q in enumerate(getattr(sp, name).quotes):
                    sources.append(locate_quote(card, name, q, f"{label}/{name}[{i}]"))
            for i, ev in enumerate(sp.ir_evidence):
                sources.append(locate_quote(card, ev.ir_item, ev.quote, f"{label}/ir_evidence[{i}]"))
            sp.quote_sources = sources
            ok_items = {s.ir_item for s in sources if s.status == "ok"}
            sp.linked_ir_items = [k for k in IR_ITEM_ORDER if k in ok_items]


# --------------------------------------------------------------------------- #
# 検証
# --------------------------------------------------------------------------- #
def validate_decomposition_v2(result: ProblemDecompositionResult, card: ObjectiveCard,
                              num_patterns: int, flags: V2Flags,
                              contradiction_sentences: Optional[List[str]] = None) -> Dict[str, Any]:
    """出力をプログラムで検証する。フラグがすべて無効なら，第1版の validate_decomposition と同じ結果になる。

    加わる検証（フラグが有効なときだけ）:
      * C1b: 目標の要素の quotes（複数）を objective で照合する
      * C2: overlaps の ID が同じパターン内の他の部分問題か
      * C4: 統合課題の数（1 パターンに最大 1），related_subproblem_ids が同じパターンの
        通常の部分問題か（2 つ以上），contradiction の引用があるか。
        部分問題数と目標の要素の割り当ては，通常の部分問題だけで数える
      * C5: contradiction の quotes が，元の IR の contradiction の文と完全に一致するか。
        IRW では contradiction_sentences（IR の objective_card.contradiction_sentences）で照合し，
        一覧そのものは書かずに場所（sentences_path）を書く
      * C6: 引用の組の照合結果（quote_sources）の集計。ir_evidence と viewpoint_evidence は，
        指定された項目（本文と根拠の記述）で照合する（項目名が不明なら不一致）
    """
    parts = _item_parts(card)
    items = {k: t + e for k, (t, e) in parts.items()}
    whole = "".join(items.values())
    main_text = {"problem": parts["problem"][0], "objective": parts["objective"][0],
                 "contradiction": parts["contradiction"][0]}

    checked: List[Dict[str, Any]] = []

    def check(where: str, quote: str, haystack: str) -> None:
        q = _squash(quote)
        checked.append({"where": where, "quote": quote, "ok": bool(q) and q in haystack})

    elements = result.ir_analysis.get("objective_elements", []) if result.ir_analysis else []
    for el in elements:
        if flags.c1b:
            for i, q in enumerate(el.get("quotes", [])):
                check(f"ir_analysis/{el.get('id', '')}[{i}]", q, main_text["objective"])
        else:
            check(f"ir_analysis/{el.get('id', '')}", el.get("quote", ""), main_text["objective"])
    for pattern in result.patterns:
        if flags.c6 and isinstance(pattern, DecompositionPatternV2):
            for i, ev in enumerate(pattern.viewpoint_evidence_items):
                check(f"{pattern.pattern_id}/viewpoint_evidence[{i}]({ev.ir_item})", ev.quote,
                      items.get(ev.ir_item, ""))
        else:
            for i, quote in enumerate(pattern.viewpoint_evidence):
                check(f"{pattern.pattern_id}/viewpoint_evidence[{i}]", quote, whole)
        for sp in pattern.subproblems:
            label = f"{pattern.pattern_id}/{sp.subproblem_id}"
            for name in ("problem", "objective", "contradiction"):
                for i, quote in enumerate(getattr(sp, name).quotes):
                    check(f"{label}/{name}[{i}]", quote, main_text[name])
            for i, ev in enumerate(sp.ir_evidence):
                hay = items.get(ev.ir_item, "") if flags.c6 else items.get(ev.ir_item, whole)
                check(f"{label}/ir_evidence[{i}]({ev.ir_item})", ev.quote, hay)

    def regular(pattern: DecompositionPattern) -> List[SubProblem]:
        if not flags.c4:
            return list(pattern.subproblems)
        return [sp for sp in pattern.subproblems if not getattr(sp, "is_integration", False)]

    lo, hi = MIN_SUBPROBLEMS, MAX_SUBPROBLEMS
    per_pattern = {p.pattern_id: len(regular(p)) for p in result.patterns}

    goal_ids = [el.get("id", "") for el in elements]
    coverage: Dict[str, Any] = {}
    if goal_ids:
        for pattern in result.patterns:
            assigned = {g for sp in regular(pattern) for g in sp.goal_elements}
            all_assigned = {g for sp in pattern.subproblems for g in sp.goal_elements}
            coverage[pattern.pattern_id] = {
                "unassigned": [g for g in goal_ids if g not in assigned],
                "unknown_ids": sorted(g for g in all_assigned if g not in goal_ids),
            }

    v: Dict[str, Any] = {
        "note": "プログラムで確かめた結果。記録するだけで分割は止めない。",
        "quotes": {
            "total": len(checked),
            "ok": sum(1 for c in checked if c["ok"]),
            "ng": [c for c in checked if not c["ok"]],
        },
        "pattern_count": {"expected": num_patterns, "actual": len(result.patterns),
                          "ok": len(result.patterns) == num_patterns},
        "subproblem_count": {"min": lo, "max": hi, "per_pattern": per_pattern,
                             "ng_patterns": [k for k, n in per_pattern.items()
                                             if not lo <= n <= hi]},
        "goal_coverage": coverage,
    }
    if flags.c4:
        v["subproblem_count"]["note"] = "通常の部分問題だけを数える（統合課題は数えない）"

    if flags.c2:
        ng: List[Dict[str, str]] = []
        total = 0
        for pattern in result.patterns:
            ids = {sp.subproblem_id for sp in pattern.subproblems}
            for sp in pattern.subproblems:
                for ov in getattr(sp, "overlaps", []):
                    total += 1
                    if ov.subproblem_id not in ids or ov.subproblem_id == sp.subproblem_id:
                        ng.append({"where": f"{pattern.pattern_id}/{sp.subproblem_id}",
                                   "subproblem_id": ov.subproblem_id, "content": ov.content})
        scope_ids = sum(1 for p in result.patterns for sp in p.subproblems
                        for it in sp.scope_out if it.subproblem_ids)
        v["overlaps"] = {"total": total, "ok": total - len(ng), "ng": ng,
                         "scope_out_with_ids": scope_ids}

    if flags.c4:
        per: Dict[str, Any] = {}
        for pattern in result.patterns:
            reg_ids = {sp.subproblem_id for sp in regular(pattern)}
            integ = [sp for sp in pattern.subproblems if getattr(sp, "is_integration", False)]
            problems: List[Dict[str, Any]] = []
            for sp in integ:
                bad_ids = [i for i in sp.related_subproblem_ids if i not in reg_ids]
                if bad_ids:
                    problems.append({"subproblem_id": sp.subproblem_id, "kind": "unknown_related_ids",
                                     "ids": bad_ids})
                if len(set(sp.related_subproblem_ids)) < 2:
                    problems.append({"subproblem_id": sp.subproblem_id, "kind": "related_ids_fewer_than_2"})
                if not sp.contradiction.quotes:
                    problems.append({"subproblem_id": sp.subproblem_id, "kind": "no_contradiction_quote"})
            types = sorted({getattr(sp, "subproblem_type", "") for sp in pattern.subproblems}
                           - {"regular", "integration"})
            per[pattern.pattern_id] = {
                "count": len(integ), "ok_count": len(integ) <= MAX_INTEGRATION,
                "integration_ids": [sp.subproblem_id for sp in integ],
                "problems": problems, "unknown_types": types,
            }
        v["integration"] = {"max_per_pattern": MAX_INTEGRATION, "per_pattern": per}

    if flags.c5:
        listed = (contradiction_sentences if contradiction_sentences is not None
                  else split_sentences(card.contradiction))
        sentences = {_sentence_key(s) for s in listed}
        ng_c: List[Dict[str, str]] = []
        total = 0
        for pattern in result.patterns:
            for sp in pattern.subproblems:
                for i, q in enumerate(sp.contradiction.quotes):
                    total += 1
                    if _sentence_key(q) not in sentences:
                        ng_c.append({"where": f"{pattern.pattern_id}/{sp.subproblem_id}/contradiction[{i}]",
                                     "quote": q})
        where = ({"sentences_path": SENTENCES_PATH} if contradiction_sentences is not None
                 else {"sentences": listed})
        v["contradiction_sentences"] = dict(where, total=total, ok=total - len(ng_c), ng=ng_c)

    if flags.c6:
        srcs = [s for p in result.patterns for sp in p.subproblems for s in getattr(sp, "quote_sources", [])]
        v["quote_sources"] = {
            "total": len(srcs),
            "ok": sum(1 for s in srcs if s.status == "ok"),
            "in_explanation": sum(1 for s in srcs if s.location == "explanation"),
            "also_in_other_items": sum(1 for s in srcs if s.status == "ok" and s.also_in),
            "ng": [asdict(s) for s in srcs if s.status != "ok"],
        }
    return v


# --------------------------------------------------------------------------- #
# 実行
# --------------------------------------------------------------------------- #
def extract_goal_elements(card: ObjectiveCard, client, config: AppConfig,
                          flags: V2Flags) -> List[Dict[str, Any]]:
    """C1a: 1 回目の呼び出しで，objective から目標の要素を取り出す。"""
    system, user = build_goal_prompt(card, flags)
    try:
        data = chat_json(client, config, system, user)
    except LLMError as exc:
        raise ProblemDecompositionError(f"目標の要素の取り出しに失敗しました: {exc}") from exc
    raw = None
    if isinstance(data, dict):
        raw = data.get("objective_elements")
        if raw is None and isinstance(data.get("ir_analysis"), dict):
            raw = data["ir_analysis"].get("objective_elements")
    elements = _parse_elements(raw, flags.c1b)
    if not elements:
        raise ProblemDecompositionError("目標の要素の取り出しの出力に objective_elements がありません。")
    return elements


def _postprocess(result: ProblemDecompositionResultV2, card: ObjectiveCard, config: AppConfig,
                 num_patterns: int, flags: V2Flags,
                 contradiction_sentences: Optional[List[str]] = None) -> None:
    """分割の出力を正規化したあとの後処理（手順 3〜6）。IRW の有無で同じ処理をする。"""
    result.model = config.model
    result.temperature = config.temperature
    result.prompt_version = PROMPT_VERSION

    id_report = renumber_ids_v2(result)
    inherit_ir_fields(result, card)
    if flags.c5:
        apply_contradiction_quotes(result)
    if flags.c6:
        derive_linked_ir_items(result, card)
    validation = validate_decomposition_v2(result, card, num_patterns, flags, contradiction_sentences)
    validation["ids"] = id_report
    result.validation = validation


def decompose_problem_v2(card: ObjectiveCard, client, config: AppConfig,
                         num_patterns: int = 3,
                         flags: Optional[V2Flags] = None,
                         ir_record: Optional[Dict[str, Any]] = None,
                         copy_check: Optional[Dict[str, Any]] = None) -> ProblemDecompositionResultV2:
    """第2版のプロンプトで IR を分割する。

    処理の流れ（第1版の decompose_problem と同じ順。C1a では 1 の前に目標の要素の取り出しが入る）:
        0. （C1a）目標の要素を取り出す（1 回目の呼び出し）
        1. プロンプトを組み立てて問い合わせる
        2. 出力を正規化する
        3. ID を振り直す（overlaps・related_subproblem_ids も付け替える）
        4. 元の IR から変わらない項目を写す
        5. （C5）contradiction の内容を選んだ文から作る（C6）linked_ir_items を引用から決める
        6. 検証して記録する
    IRW では ir_record（IR のレコード全体）を使い，_decompose_irw で処理する。
    照合の記録は copy_check（ir_copy_check.json の中身）に書き足していく。
    """
    flags = flags or V2Flags()
    if client is None or config is None or not config.use_llm:
        raise ProblemDecompositionError(
            "問題分割AIエージェントを実行できません。"
            "OPENAI_API_KEY を設定し，LLMを利用できる状態にしてください。"
        )
    if num_patterns < 1:
        raise ProblemDecompositionError("num_patterns は1以上を指定してください。")

    config = config.for_decomposition()
    if flags.irw:
        return _decompose_irw(card, ir_record, client, config, num_patterns, flags, copy_check)
    goal_elements = extract_goal_elements(card, client, config, flags) if flags.c1a else None

    system, user = build_decomposition_prompt(card, num_patterns, flags, goal_elements)
    try:
        data = chat_json(client, config, system, user)
    except LLMError as exc:
        raise ProblemDecompositionError(f"問題分割AIエージェントの実行に失敗しました: {exc}") from exc

    result = _parse_decomposition_v2(data, flags, generator_mode="llm", goal_elements=goal_elements)
    _postprocess(result, card, config, num_patterns, flags)
    return result


# --------------------------------------------------------------------------- #
# IRW（案B）: IR 全体を受け取り，情報を追加した IR 全体を出力させる
# --------------------------------------------------------------------------- #
def _decompose_irw(card: ObjectiveCard, ir_record: Optional[Dict[str, Any]], client,
                   config: AppConfig, num_patterns: int, flags: V2Flags,
                   copy_check: Optional[Dict[str, Any]]) -> ProblemDecompositionResultV2:
    """IRW の処理の流れ（設計の中心となる考え方 15）。

        1. IR（v0）: ir_record をそのまま（複製して）使う
        2. 呼び出し 1: IR 全体に objective_card.objective_elements を追加して出力させる
        3. 照合 → IR（v1）。一致しなければ再試行し，上限で止める
           （C5）コードが objective_card.contradiction_sentences を追加する
        4. 呼び出し 2: IR（v1）全体に problem_decomposition を追加して出力させる
        5. 照合
        6. 後処理（IRW なしと同じ）の結果を problem_decomposition に入れ，divergence_log に記録する
    card は ir_record から作った ObjectiveCard（C5・C6・項目の写しに使う。中身は照合で v1 と一致する）。
    戻り値の ir_record に IR（v2）を入れる。
    """
    if not flags.c1a:
        raise ProblemDecompositionError(
            "IRW は C1a（目標の要素の取り出しを別の呼び出しにする）が有効なときだけ使えます。"
            "C1a を無効にする場合は IRW も無効にしてください（--v2-disable C1a,IRW）。")
    _require_ir_record(flags, ir_record)
    v0 = copy.deepcopy(ir_record)
    card_dict = v0.get("objective_card")
    if not isinstance(card_dict, dict):
        raise ProblemDecompositionError("IRW では，最上位に objective_card がある IR だけを扱います。")
    if any(k in card_dict for k in ("objective_elements", "contradiction_sentences")) \
            or "problem_decomposition" in v0:
        raise ProblemDecompositionError(
            "この IR には，問題分割で追加する項目（objective_elements・contradiction_sentences・"
            "problem_decomposition）がすでにあります。問題分割の前の IR を入力にしてください。")
    # 目標の要素は IR の中で渡るので，C7（目標の要素の節を JSON にする）は使わない
    flags = replace(flags, c7=False)
    if copy_check is None:
        copy_check = new_copy_check(config)
    else:
        copy_check.update({k: v for k, v in new_copy_check(config).items() if k not in copy_check})

    system, user = build_goal_prompt(card, flags, v0)
    try:
        v1 = run_ir_call(client, config, system, user, v0, [("objective_card", "objective_elements")],
                         PROCESS_GOALS, copy_check)
    except IRCopyError as exc:
        raise ProblemDecompositionError(f"目標の要素の取り出しに失敗しました: {exc}") from exc
    call1 = copy_check["calls"][-1]
    goal_elements = _parse_elements(v1["objective_card"].get("objective_elements"), flags.c1b)
    if not goal_elements:
        raise ProblemDecompositionError("目標の要素の取り出しの出力に objective_elements がありません。")

    # C5: 文の一覧を，コードが IR に追加してから呼び出し 2 に渡す（LLM の入力は IR だけにする）
    sentences: Optional[List[str]] = None
    log_entries = [divergence_log_entry(PROCESS_GOALS, "llm", [OBJECTIVE_ELEMENTS_PATH], call1)]
    if flags.c5:
        started = now()
        sentences = split_sentences(v1["objective_card"].get("contradiction", ""))
        v1 = with_contradiction_sentences(v1, sentences)
        log_entries.append(divergence_log_entry(PROCESS_SENTENCES, "code", [SENTENCES_PATH],
                                                started_at=started, finished_at=now()))

    return _irw_call2(card, v1, goal_elements, sentences, client, config, num_patterns, flags,
                      copy_check, log_entries)


def _irw_call2(card: ObjectiveCard, v1: Dict[str, Any], goal_elements: List[Dict[str, Any]],
               sentences: Optional[List[str]], client, config: AppConfig, num_patterns: int,
               flags: V2Flags, copy_check: Dict[str, Any],
               log_entries: List[Dict[str, Any]]) -> ProblemDecompositionResultV2:
    """IRW の呼び出し 2（分割）から後（照合・後処理・divergence_log）。

    log_entries はこれより前の処理の記録で，呼び出し 2 の記録の前に divergence_log に足す。
    """
    system, user = build_decomposition_prompt(card, num_patterns, flags, goal_elements, ir_record=v1)
    try:
        v2 = run_ir_call(client, config, system, user, v1, [("problem_decomposition",)],
                         PROCESS_DECOMPOSITION, copy_check)
    except IRCopyError as exc:
        raise ProblemDecompositionError(f"問題分割AIエージェントの実行に失敗しました: {exc}") from exc
    call2 = copy_check["calls"][-1]

    post_started = now()
    raw_pd = v2["problem_decomposition"]
    result = _parse_decomposition_v2(raw_pd, flags, generator_mode="llm", goal_elements=goal_elements)
    _postprocess(result, card, config, num_patterns, flags, sentences)
    v2["problem_decomposition"] = problem_decomposition_for_ir(result)
    added, modified, removed = _diff_llm_output(raw_pd, v2["problem_decomposition"])
    post = divergence_log_entry(PROCESS_POSTPROCESS, "code", added, started_at=post_started,
                                finished_at=now(), modified=modified, removed=removed)
    append_divergence_log(v2, log_entries + [
        divergence_log_entry(PROCESS_DECOMPOSITION, "llm", ["problem_decomposition"], call2),
        post,
    ])
    result.ir_record = v2
    return result


def decompose_from_goal_ir(ir_v1: Dict[str, Any], client, config: AppConfig,
                           num_patterns: int = 3, flags: Optional[V2Flags] = None,
                           copy_check: Optional[Dict[str, Any]] = None) -> ProblemDecompositionResultV2:
    """目標の要素を追加済みの IR（IR（v1）。改訂案の流れの S3 の ir_s3.json）から，IRW の呼び出し 2 以降を行う。

    改訂案の流れ（2026-12-07）では，目標の要素の取り出し（呼び出し 1）は S3 で行う。S4 で同じ取り出しを
    繰り返さないよう，ここでは呼び出し 2（分割）から始める。処理は decompose_problem_v2 の IRW と同じ。
    contradiction_sentences がなければ（C5），呼び出し 2 の前にコードが追加する。
    config は全体の設定（for_decomposition() はここで通す）。
    """
    flags = flags or V2Flags()
    if not (flags.irw and flags.c1a):
        raise ProblemDecompositionError("decompose_from_goal_ir は IRW と C1a が有効なときだけ使えます。")
    if client is None or config is None or not config.use_llm:
        raise ProblemDecompositionError(
            "問題分割AIエージェントを実行できません。"
            "OPENAI_API_KEY を設定し，LLMを利用できる状態にしてください。")
    config = config.for_decomposition()
    v1 = copy.deepcopy(ir_v1)
    card_dict = v1.get("objective_card")
    if not isinstance(card_dict, dict):
        raise ProblemDecompositionError("最上位に objective_card がある IR だけを扱います。")
    if "problem_decomposition" in v1:
        raise ProblemDecompositionError("この IR には problem_decomposition がすでにあります。"
                                        "分割の前の IR を入力にしてください。")
    goal_elements = _parse_elements(card_dict.get("objective_elements"), flags.c1b)
    if not goal_elements:
        raise ProblemDecompositionError("IR に目標の要素（objective_card.objective_elements）がありません。")
    flags = replace(flags, c7=False)
    if copy_check is None:
        copy_check = new_copy_check(config)
    else:
        copy_check.update({k: v for k, v in new_copy_check(config).items() if k not in copy_check})

    sentences: Optional[List[str]] = None
    log_entries: List[Dict[str, Any]] = []
    if flags.c5:
        if isinstance(card_dict.get("contradiction_sentences"), list):
            sentences = [str(x) for x in card_dict["contradiction_sentences"]]
        else:
            started = now()
            sentences = split_sentences(card_dict.get("contradiction", ""))
            v1 = with_contradiction_sentences(v1, sentences)
            log_entries.append(divergence_log_entry(PROCESS_SENTENCES, "code", [SENTENCES_PATH],
                                                    started_at=started, finished_at=now()))
    card = normalize_objective_card(v1["objective_card"])
    return _irw_call2(card, v1, goal_elements, sentences, client, config, num_patterns, flags,
                      copy_check, log_entries)


def with_contradiction_sentences(ir: Dict[str, Any], sentences: List[str]) -> Dict[str, Any]:
    """IR の objective_card の contradiction の直後に contradiction_sentences を入れた複製を返す。"""
    out = copy.deepcopy(ir)
    card: Dict[str, Any] = {}
    for k, v in out["objective_card"].items():
        card[k] = v
        if k == "contradiction":
            card["contradiction_sentences"] = list(sentences)
    if "contradiction_sentences" not in card:
        card["contradiction_sentences"] = list(sentences)
    out["objective_card"] = card
    return out


def _diff_llm_output(raw: Any, final: Any) -> Tuple[List[str], List[str], List[str]]:
    """LLM の出力（raw）と後処理の後（final）を比べ，(added, modified, removed) を返す。

    * added: コードが追加した項目の場所。配列の要素は [*] でまとめ，追加した項目の中は数えない
      （例: problem_decomposition.patterns[*].subproblems[*].linked_ir_items）
    * modified: LLM が書いた値をコードが書き換えた場所。要素ごとに記録する
      （ID の振り直し，scope_out の文字列をオブジェクトにする正規化，前後の空白の除去など。
      例: problem_decomposition.patterns[1].subproblems[0].subproblem_id）
    * removed: LLM が書いたが，正規化で除いた場所（要素ごと）
    配列は位置で対応させる（正規化で無効な要素を除いた場合は，その後ろの要素がずれて記録される）。
    書き換える前の値は，ir_copy_check.json の生の出力にある。
    """
    added: set = set()
    modified: List[str] = []
    removed: List[str] = []

    def walk(r: Any, f: Any, path: str, wild: str) -> None:
        if isinstance(r, dict) and isinstance(f, dict):
            for k, v in f.items():
                if k in r:
                    walk(r[k], v, f"{path}.{k}", f"{wild}.{k}")
                else:
                    added.add(f"{wild}.{k}")
            removed.extend(f"{path}.{k}" for k in r if k not in f)
        elif isinstance(r, list) and isinstance(f, list):
            for i, v in enumerate(f):
                if i < len(r):
                    walk(r[i], v, f"{path}[{i}]", f"{wild}[*]")
                else:
                    added.add(f"{wild}[*]")
            removed.extend(f"{path}[{i}]" for i in range(len(f), len(r)))
        elif json_kind(r) != json_kind(f) or r != f:
            modified.append(path)

    walk(raw, final, "problem_decomposition", "problem_decomposition")
    return sorted(added), modified, removed


def problem_decomposition_for_ir(result: ProblemDecompositionResultV2) -> Dict[str, Any]:
    """IR（v2）の problem_decomposition。後処理まで済んだ分割結果（problem_decomposition.json と同じ形）。

    目標の要素は objective_card.objective_elements にあるので，ir_analysis には注記と場所だけを書く。
    """
    d = result.to_dict()
    if "ir_analysis" in d:
        d["ir_analysis"] = {"note": IR_ANALYSIS_NOTE, "objective_elements_path": OBJECTIVE_ELEMENTS_PATH}
    return d


def is_ir_with_decomposition(data: Any) -> bool:
    """IRW で保存した IR（v2。ir_decomposed.json）か。"""
    return (isinstance(data, dict) and isinstance(data.get("problem_decomposition"), dict)
            and isinstance(data.get("objective_card"), dict))


def decomposition_from_ir(ir: Dict[str, Any]) -> ProblemDecompositionResultV2:
    """IR（v2）から分割結果を作る（md の作成と，--decomposition-json での読み込みに使う）。

    problem_decomposition に，objective_card.objective_elements を ir_analysis として戻して読む。
    """
    data = copy.deepcopy(ir["problem_decomposition"])
    if isinstance(data.get("ir_analysis"), dict):
        data["ir_analysis"] = {"note": IR_ANALYSIS_NOTE,
                               "objective_elements": ir["objective_card"].get("objective_elements")}
    result = _load_v2_dict(data)
    result.ir_record = copy.deepcopy(ir)
    return result


def load_any_decomposition_json(path: str) -> ProblemDecompositionResult:
    """保存済みの分割結果を読み込む。prompt_version が v2 なら第2版として，それ以外は第1版の関数で読む。

    IRW で保存した IR（v2。ir_decomposed.json）も受け付ける（decomposition_from_ir）。
    """
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as exc:
        raise ProblemDecompositionError(
            f"問題分割結果の JSON を読み込めません: {path}\n  → {exc}") from exc
    if is_ir_with_decomposition(data):
        return decomposition_from_ir(data)
    if not (isinstance(data, dict) and data.get("prompt_version") == PROMPT_VERSION):
        return load_decomposition_json(path)
    return _load_v2_dict(data)


def _load_v2_dict(data: Dict[str, Any]) -> ProblemDecompositionResultV2:
    """第2版の分割結果（problem_decomposition.json の中身）を読む。"""
    raw_flags = data.get("v2_flags") or {}
    flags = V2Flags(**{f.name: bool(raw_flags.get(f.name, False)) for f in fields(V2Flags)})
    elements = None
    if flags.c1a and isinstance(data.get("ir_analysis"), dict):
        elements = _parse_elements(data["ir_analysis"].get("objective_elements"), flags.c1b)
    result = _parse_decomposition_v2(data, flags, str(data.get("generator_mode") or "").strip(),
                                     goal_elements=elements)
    result.model = str(data.get("model") or "")
    temperature = data.get("temperature")
    result.temperature = float(temperature) if isinstance(temperature, (int, float)) else None
    result.prompt_version = PROMPT_VERSION
    if isinstance(data.get("validation"), dict):
        result.validation = data["validation"]
    return result


def pattern_for_downstream(decomposition: ProblemDecompositionResult,
                           pattern: DecompositionPattern,
                           include_integration: bool = False) -> DecompositionPattern:
    """後段（検索語の生成）へ渡すパターンを返す。

    第2版の出力では，既定で統合課題を除く（統合課題の扱いは第3版で依存関係・統合の条件と合わせて決める）。
    include_integration=True なら除かない。第2版以外の出力では，受け取ったパターンをそのまま返す。
    """
    if decomposition.prompt_version != PROMPT_VERSION or include_integration:
        return pattern
    kept = [sp for sp in pattern.subproblems if not getattr(sp, "is_integration", False)]
    if len(kept) == len(pattern.subproblems):
        return pattern
    filtered = copy.copy(pattern)
    filtered.subproblems = kept
    return filtered
