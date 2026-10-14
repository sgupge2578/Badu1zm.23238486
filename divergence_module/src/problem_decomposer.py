"""
problem_decomposer.py
=====================
IR（ObjectiveCard）を複数の部分問題に分割する。

本モジュールは，発散支援モジュールにおける最初の追加工程である
「問題分割AIエージェント」を担当する。

従来のように IR 全体から直接キーワードや企画案を生成するのではなく，
まず IR に含まれる問題意識を複数の部分問題へ分解する。

これにより，後続工程である
    - 部分問題ごとの検索語生成
    - 部分問題ごとの文献・特許検索
    - 部分問題ごとのアイデアの種抽出
    - 複数の種を組み合わせた企画案生成
へ接続しやすくする。

本研究では，問題分割を AI エージェントの役割として扱う。
そのため，LLM が利用できない場合の rule-based fallback は行わず，
設定不足または実行失敗として明示的にエラーを返す。

プロンプトは 2 版ある（prompt_version）。
    - subir（既定。2026-10-15〜）: 部分問題を，元の IR と同じ項目名（problem・objective・
      contradiction）を持つ「小さな IR」として出力させる。分割方針（根拠の引用，目標の要素の
      割り当て，扱うこと・扱わないこと，外部の制約だけを constraints に書く，など）を
      プロンプトに明記し，出力をプログラムで検証する（validate_decomposition）。
    - legacy: 2026-10-14 までのプロンプト。比較のために残している。
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

from config import AppConfig
from llm_client import LLMError, chat_json
from models import (
    IR_ANALYSIS_NOTE,
    DecompositionPattern,
    IREvidence,
    IRField,
    ObjectiveCard,
    ProblemDecompositionResult,
    ScopeItem,
    SubProblem,
)


PROMPT_VERSIONS = ("subir", "legacy")

# subir での部分問題数（1 パターンあたり）。目標の要素の数とは結びつけない
# （1 つの部分問題に複数の目標の要素を割り当ててよい）
MIN_SUBPROBLEMS = 2
MAX_SUBPROBLEMS = 6
# legacy プロンプトが指示している部分問題数（比較の集計用）
LEGACY_MIN_SUBPROBLEMS = 3
LEGACY_MAX_SUBPROBLEMS = 6


class ProblemDecompositionError(Exception):
    """問題分割AIエージェントに関する例外。"""


def _format_explanations(card: ObjectiveCard) -> str:
    """ObjectiveCard内の根拠情報をプロンプト用の文字列に整形する。

    問題分割では，problem だけでなく，contradiction，objective，value，
    さらに各 explanation を参照することで，IRの文脈からずれにくい分割を行う。
    """

    explanations = card.all_explanations()
    lines: List[str] = []

    # 「項目名: 根拠1, 根拠2, ...」という入れ子の箇条書きに整形する。
    # 根拠が空の項目は行を作らない（プロンプトに無駄な空項目を渡さないため）。
    for key, items in explanations.items():
        if not items:
            continue

        lines.append(f"- {key}:")
        for item in items:
            lines.append(f"  - {item}")

    if not lines:
        return "（根拠情報なし）"

    return "\n".join(lines)


def _format_ir(card: ObjectiveCard) -> str:
    """問題分割AIエージェントに渡すIR情報を文字列化する。

    IRの主要項目をまとめて渡すことで，AIエージェントが
    どの課題・矛盾・目的・価値をもとに分割すべきかを明確にする。
    """

    # 主要項目は「キー: 値」形式で列挙し，AIがIR項目名（problem など）を
    # linked_ir_items にそのまま使えるようにする。
    lines: List[str] = [
        f"- target_user: {card.target_user}",
        f"- problem: {card.problem}",
        f"- contradiction: {card.contradiction}",
        f"- objective: {card.objective}",
        f"- value: {card.value}",
        f"- background: {card.background}",
    ]

    # extras は存在するときだけ追加する
    if card.extras:
        lines.append(f"- extras: {', '.join(card.extras)}")

    # 根拠（explanations）は別セクションとして続ける
    lines.append("")
    lines.append("## explanations")
    lines.append(_format_explanations(card))

    return "\n".join(lines)


def _build_prompt_legacy(card: ObjectiveCard, num_patterns: int) -> Tuple[str, str]:
    """問題分割AIエージェント用の system / user プロンプトを作成する（legacy 版）。

    2026-10-14 までのプロンプト。subir 版との比較のために，文面を変えずに残している。

    このプロンプトでは，AIに企画案や解決策を出させず，
    あくまで「検索・調査すべき部分問題」へ分割するように制約する。
    """

    # system: エージェントの役割（＝解決策ではなく問題分割を担当する）を固定する
    system = (
        "あなたはソフトウェア企画支援における問題分割AIエージェントです。"
        "あなたの役割は，IRから直接アイデアや解決策を出すことではありません。"
        "IRに含まれる問題意識を複数の部分問題に分解し，"
        "後続の検索語生成・文献検索・アイデアの種抽出につながる形で整理することです。"
        "出力は指定されたJSON形式のみとし，説明文やMarkdownは出力しないでください。"
    )

    # user: 入力IR・制約条件・分割観点の例・出力スキーマを具体的に与える。
    # 「分割は1通りではない」ことを明示し，観点の異なる複数パターンを生成させる。
    user = f"""# 入力IR
{_format_ir(card)}

# 指示
IRに含まれる問題を，複数の観点から部分問題に分割してください。

# 重要条件
- 企画案やアプリ案を出してはいけません。
- 解決策ではなく，検索・調査すべき部分問題に分けてください。
- 分割パターンは {num_patterns} 件作ってください。
- 各パターンは異なる観点にしてください。
- 1つのパターンには，3〜6個程度の部分問題を含めてください。
- 問題分割は1通りではないことを前提にしてください。
- 各部分問題には，どのIR項目に対応するかを linked_ir_items に入れてください。
- search_intent には，その部分問題に対してどのような文献・特許を探したいかを書いてください。
- constraints には，IRから読み取れる制約条件を入れてください。
- 特定の解決策や機能名ではなく，調査・探索すべき問題として表現してください。

# 分割観点の例
以下は例です。IRの内容に応じて，必要なら別の観点を使っても構いません。

- 時間制約中心
- 関係者・役割中心
- 矛盾・トレードオフ中心
- 提供価値中心
- 利用場面中心
- 心理的負担中心
- 実現条件・制約中心

# 出力JSONスキーマ
{{
  "patterns": [
    {{
      "pattern_id": "DP-001",
      "pattern_name": "時間制約中心の分割",
      "viewpoint": "どの観点で分割したか",
      "reason": "なぜこの分割がIRに対して有効か",
      "subproblems": [
        {{
          "subproblem_id": "SP-001",
          "name": "部分問題名",
          "description": "部分問題の説明",
          "decomposition_axis": "time_constraint",
          "linked_ir_items": ["problem", "objective"],
          "search_intent": "この部分問題に対して探すべき文献・特許の方向性",
          "constraints": ["IRから読み取れる制約1", "IRから読み取れる制約2"]
        }}
      ]
    }}
  ]
}}

# 出力
上記スキーマに従うJSONオブジェクトのみを出力してください。
"""

    return system, user


def _build_prompt_subir(card: ObjectiveCard, num_patterns: int) -> Tuple[str, str]:
    """問題分割AIエージェント用の system / user プロンプトを作成する（subir 版）。

    部分問題を，元の IR と同じ項目名を持つ「小さな IR」として出力させる。
    分割の手順と条件を明記し，根拠はすべて IR の原文からの引用で示させる。
    IR に固有の語や例は入れない（特定の IR でだけ結果が良く見えるのを避けるため）。
    出力スキーマの例には具体的な観点名を書かない（例の観点が毎回選ばれるのを避けるため）。
    target_user・value・background はコードで元の IR から引き継ぐので書かせない。
    """

    system = (
        "あなたはソフトウェア企画支援における問題分割AIエージェントです。"
        "あなたの役割は，IR（利用者の問題意識を構造化したもの）を，"
        "後続の文献・特許の調査の単位となる部分問題に分けることです。"
        "部分問題はそれぞれ，元のIRと同じ項目（problem・objective・contradiction）を持つ"
        "小さなIRとして書きます。アイデアや解決策は出しません。"
        "出力は指定されたJSON形式のみとし，説明文やMarkdownは出力しないでください。"
    )

    user = f"""# 入力IR
{_format_ir(card)}

# 手順
1. objective を読み，並列に書かれている要素（達成したい状態の要素）に分けてください。
   各要素に ID（G1, G2, …）を付け，objective の原文から該当する部分をそのまま引用してください。
   これは，部分問題に目標の要素を割り当てるための作業メモです（ir_analysis に書きます）。
2. 分割の観点を {num_patterns} 個決めてください。観点の選び方は「観点の選び方」に従ってください。
   観点ごとに，その観点を選んだ根拠となるIRの記述をそのまま引用してください。
3. 観点ごとに，IRを{MIN_SUBPROBLEMS}個以上{MAX_SUBPROBLEMS}個以下の部分問題に分けてください。これが1つの分割パターンになります。
4. 各部分問題に，手順1の目標の要素を1つ以上割り当ててください。
   1つの部分問題に複数の目標の要素を割り当ててもかまいません。
   1つの分割パターンの中で，すべての目標の要素が，いずれかの部分問題に割り当てられるようにしてください。
5. 各部分問題を「部分問題の項目」に従って書いてください。

# 観点の選び方
観点は，IRの次のような構造のどれに注目するかで決めます。
IRの内容に合うものを選び，複数の分割パターンが同じ構造に偏らないようにしてください。
並び順に意味はありません。ここにない注目点を使ってもかまいません。
- objective のどの要素を中心に据えるか
- contradiction で両立しにくいもののうち，どちらの側から見るか
- 関わる人・役割の違い
- 問題が起きる場面・時間・手順の違い
- problem や explanations に書かれた原因・背景の違い

# 部分問題の項目
- name: 部分問題の名前
- description: この部分問題で何を調べるか（1〜2文）
- problem: 元のIRの problem のうち，この部分問題に関わる部分
  - content: 部分問題に合わせて書いた内容
  - quotes: その根拠として，元のIRの problem からそのまま引用した文字列（1つ以上）
- objective: 元のIRの objective のうち，この部分問題に関わる部分（content と quotes。quotes は objective から引用）
- contradiction: 元のIRの contradiction のうち，この部分問題に関わる部分（content と quotes。quotes は contradiction から引用）。
  関わる部分がなければ，content を空文字，quotes を空配列にしてください。
- goal_elements: 割り当てた目標の要素の ID（手順1の ID）
- scope_in: この部分問題で扱うこと（短い句の箇条書き）
- scope_out: この部分問題で扱わないこと（短い句の箇条書き）。
  同じ分割パターンの他の部分問題と扱う内容が重なる場合は，重ねてかまいませんが，
  重なる部分問題の ID と重なる内容を，ここに必ず書いてください。
- ir_evidence: この部分問題の根拠となるIRの記述（IRの項目名と，原文からそのまま引用した文字列）
- linked_ir_items: この部分問題が対応するIRの項目名
- search_intent: この部分問題について，文献・特許からどのような知見を探したいか
- constraints: IRに書かれている外部の制約（時間・人手・費用・場所・設備など）だけを書いてください。
  利用者が守りたいこと・こだわり・重視していることは constraints に書かず，objective または contradiction に書いてください。
- decomposition_axis: 観点を表す短い英語のラベル（小文字とアンダースコア）

# 守ること
- 企画案・アプリ案・解決策（特定の手段・製品・機能）を書かないでください。name・description・search_intent も同じです。
- 引用（ir_analysis の quote，problem・objective・contradiction の quotes，ir_evidence の quote，viewpoint_evidence）は，
  IRの原文から一字一句そのまま抜き出してください。要約・言い換え・省略記号（…）は使わないでください。
- target_user・value・background は書かないでください（元のIRの値をそのまま使います）。
- pattern_id は DP-001 から，subproblem_id は全パターンを通して SP-001 から連番にしてください。

# 出力JSONスキーマ
{{
  "ir_analysis": {{
    "objective_elements": [
      {{"id": "G1", "element": "目標の要素", "quote": "objective からの引用"}}
    ]
  }},
  "patterns": [
    {{
      "pattern_id": "DP-001",
      "pattern_name": "分割パターンの名前",
      "viewpoint": "どの観点で分割したか",
      "viewpoint_evidence": ["この観点を選んだ根拠となるIRの記述の引用"],
      "reason": "なぜこの分割がIRに対して有効か",
      "subproblems": [
        {{
          "subproblem_id": "SP-001",
          "name": "部分問題の名前",
          "description": "この部分問題で何を調べるか",
          "problem": {{"content": "部分問題に合わせた内容", "quotes": ["problem からの引用"]}},
          "objective": {{"content": "部分問題に合わせた内容", "quotes": ["objective からの引用"]}},
          "contradiction": {{"content": "部分問題に合わせた内容（なければ空文字）", "quotes": ["contradiction からの引用"]}},
          "goal_elements": ["G1"],
          "scope_in": ["扱うこと"],
          "scope_out": [
            {{"content": "扱わないこと", "subproblem_ids": []}},
            {{"content": "他の部分問題と重なる内容", "subproblem_ids": ["SP-002"]}}
          ],
          "ir_evidence": [{{"ir_item": "IRの項目名", "quote": "原文からの引用"}}],
          "linked_ir_items": ["IRの項目名"],
          "search_intent": "文献・特許から探したい知見",
          "constraints": ["IRに書かれた外部の制約"],
          "decomposition_axis": "観点のラベル"
        }}
      ]
    }}
  ]
}}

# 出力
上記スキーマに従うJSONオブジェクトのみを出力してください。
"""

    return system, user


def build_prompt(card: ObjectiveCard, num_patterns: int,
                 prompt_version: str = "subir") -> Tuple[str, str]:
    """プロンプトの版に応じて system / user プロンプトを返す。"""
    if prompt_version == "legacy":
        return _build_prompt_legacy(card, num_patterns)
    if prompt_version == "subir":
        return _build_prompt_subir(card, num_patterns)
    raise ProblemDecompositionError(f"不明なプロンプトの版です: {prompt_version}")


def _as_str_list(value: Any) -> List[str]:
    """LLM出力の値を文字列リストに正規化する。

    linked_ir_items や constraints が文字列で返された場合でも，
    後続処理で扱いやすいように List[str] にそろえる。
    """

    if value is None:
        return []

    # 配列で返ってきた場合: 各要素を文字列化し，空要素は落とす
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]

    # 単一値で返ってきた場合: 要素1件のリストとして扱う
    text = str(value).strip()
    return [text] if text else []


def _as_ir_field(value: Any) -> IRField:
    """problem / objective / contradiction の値を IRField に正規化する。

    {"content", "quotes"} の形を想定するが，quote（単数）や文字列だけの場合も受け付ける。
    """
    if isinstance(value, dict):
        quotes = _as_str_list(value.get("quotes", value.get("quote")))
        return IRField(content=str(value.get("content") or "").strip(), quotes=quotes)
    if value is None:
        return IRField()
    return IRField(content=str(value).strip())


def _as_scope_items(value: Any) -> List[ScopeItem]:
    """scope_out を ScopeItem のリストに正規化する（文字列だけの項目も受け付ける）。"""
    if not isinstance(value, list):
        value = [value] if value else []
    items: List[ScopeItem] = []
    for raw in value:
        if isinstance(raw, dict):
            content = str(raw.get("content") or "").strip()
            ids = _as_str_list(raw.get("subproblem_ids"))
        else:
            content, ids = str(raw).strip(), []
        if content:
            items.append(ScopeItem(content=content, subproblem_ids=ids))
    return items


def _as_evidence(value: Any) -> List[IREvidence]:
    """ir_evidence を IREvidence のリストに正規化する。"""
    if not isinstance(value, list):
        value = [value] if value else []
    items: List[IREvidence] = []
    for raw in value:
        if isinstance(raw, dict):
            ev = IREvidence(ir_item=str(raw.get("ir_item") or "").strip(),
                            quote=str(raw.get("quote") or "").strip())
        else:
            ev = IREvidence(quote=str(raw).strip())
        if ev.quote:
            items.append(ev)
    return items


def _parse_subproblem(
    raw_sp: Dict[str, Any],
    pattern_index: int,
    subproblem_index: int,
) -> Optional[SubProblem]:
    """LLM出力の1つの部分問題を SubProblem に変換する。

    name または description が空の場合は，有効な部分問題として扱わず None を返す。
    """

    # ID が返ってこない場合は，パターン番号と通し番号から機械的に採番する
    # （後段で企画案が「どの部分問題由来か」を必ず参照できるようにするため）。
    subproblem = SubProblem(
        subproblem_id=str(
            raw_sp.get("subproblem_id")
            or f"SP-{pattern_index:03d}-{subproblem_index:03d}"
        ).strip(),
        name=str(raw_sp.get("name", "")).strip(),
        description=str(raw_sp.get("description", "")).strip(),
        decomposition_axis=str(raw_sp.get("decomposition_axis", "")).strip(),
        linked_ir_items=_as_str_list(raw_sp.get("linked_ir_items")),
        search_intent=str(raw_sp.get("search_intent", "")).strip(),
        constraints=_as_str_list(raw_sp.get("constraints")),
        # 以下は subir の項目。legacy の出力や保存済みの分割結果では空のまま
        # （target_user・value・background は保存済みの値があれば読み，
        #   新しく分割したときは inherit_ir_fields() で元の IR から引き継ぐ）
        target_user=str(raw_sp.get("target_user") or "").strip(),
        value=str(raw_sp.get("value") or "").strip(),
        background=str(raw_sp.get("background") or "").strip(),
        problem=_as_ir_field(raw_sp.get("problem")),
        objective=_as_ir_field(raw_sp.get("objective")),
        contradiction=_as_ir_field(raw_sp.get("contradiction")),
        goal_elements=_as_str_list(raw_sp.get("goal_elements")),
        scope_in=_as_str_list(raw_sp.get("scope_in")),
        scope_out=_as_scope_items(raw_sp.get("scope_out")),
        ir_evidence=_as_evidence(raw_sp.get("ir_evidence")),
    )

    # 名称も説明も無いものは中身が無いため，部分問題として採用しない
    if not subproblem.name and not subproblem.description:
        return None

    return subproblem


def _parse_pattern(
    raw_pattern: Dict[str, Any],
    pattern_index: int,
) -> Optional[DecompositionPattern]:
    """LLM出力の1つの分割パターンを DecompositionPattern に変換する。

    有効な部分問題を1つも含まない場合は None を返す。
    """

    # subproblems が配列でない（想定外の型）場合は空として扱い，落とさずに進む
    raw_subproblems = raw_pattern.get("subproblems", [])
    if not isinstance(raw_subproblems, list):
        raw_subproblems = []

    subproblems: List[SubProblem] = []

    # 部分問題を1件ずつ変換し，有効なものだけを残す
    for subproblem_index, raw_sp in enumerate(raw_subproblems, start=1):
        if not isinstance(raw_sp, dict):
            continue

        subproblem = _parse_subproblem(
            raw_sp,
            pattern_index=pattern_index,
            subproblem_index=subproblem_index,
        )

        if subproblem is not None:
            subproblems.append(subproblem)

    # 部分問題が1件も無いパターンは，分割として意味を持たないので捨てる
    if not subproblems:
        return None

    return DecompositionPattern(
        pattern_id=str(raw_pattern.get("pattern_id") or f"DP-{pattern_index:03d}").strip(),
        pattern_name=str(raw_pattern.get("pattern_name", "")).strip(),
        viewpoint=str(raw_pattern.get("viewpoint", "")).strip(),
        reason=str(raw_pattern.get("reason", "")).strip(),
        subproblems=subproblems,
        viewpoint_evidence=_as_str_list(raw_pattern.get("viewpoint_evidence")),
    )


def _parse_decomposition(data: Any, generator_mode: str) -> ProblemDecompositionResult:
    """LLM出力を ProblemDecompositionResult に変換する。

    LLMから返されたJSONが期待スキーマから多少ずれていても，
    patterns 配下の有効な分割パターンと部分問題を可能な範囲で抽出する。
    """

    # 最上位が JSON オブジェクトでなければ，スキーマ違反として扱う
    if not isinstance(data, dict):
        raise ProblemDecompositionError(
            "問題分割AIエージェントの出力がJSONオブジェクトではありません。"
        )

    raw_patterns = data.get("patterns", [])
    if not isinstance(raw_patterns, list):
        raise ProblemDecompositionError(
            "問題分割AIエージェントの出力に patterns 配列がありません。"
        )

    patterns: List[DecompositionPattern] = []

    # 1パターンずつ変換する。壊れた要素は読み飛ばし，取れる分だけを活かす
    for pattern_index, raw_pattern in enumerate(raw_patterns, start=1):
        if not isinstance(raw_pattern, dict):
            continue

        pattern = _parse_pattern(raw_pattern, pattern_index=pattern_index)

        if pattern is not None:
            patterns.append(pattern)

    # 1件も残らなかった場合は，後続工程へ渡せないため明示的に失敗させる
    if not patterns:
        raise ProblemDecompositionError(
            "問題分割AIエージェントの出力から有効な分割パターンを取得できませんでした。"
        )

    # subir の作業メモ（目標の要素の読み取り）。評価の中心概念とは別物であることを明記して保持する
    ir_analysis: Dict[str, Any] = {}
    raw_analysis = data.get("ir_analysis")
    if isinstance(raw_analysis, dict) and raw_analysis.get("objective_elements"):
        elements = []
        for raw in raw_analysis.get("objective_elements") or []:
            if not isinstance(raw, dict):
                continue
            elements.append({
                "id": str(raw.get("id") or "").strip(),
                "element": str(raw.get("element") or "").strip(),
                "quote": str(raw.get("quote") or "").strip(),
            })
        ir_analysis = {"note": IR_ANALYSIS_NOTE, "objective_elements": elements}

    return ProblemDecompositionResult(
        patterns=patterns,
        generator_mode=generator_mode,
        ir_analysis=ir_analysis,
    )


def inherit_ir_fields(result: ProblemDecompositionResult, card: ObjectiveCard) -> None:
    """部分問題で変わらない IR 項目（target_user・value・background）を元の IR から写す。

    LLM には書かせない項目なので，ここでコードが埋める。
    """
    for pattern in result.patterns:
        for sp in pattern.subproblems:
            sp.target_user = card.target_user
            sp.value = card.value
            sp.background = card.background


def renumber_ids(result: ProblemDecompositionResult) -> Dict[str, Any]:
    """パターン ID と部分問題 ID を，全パターンを通して一意の連番に振り直す。

    LLM が付けた ID はパターンをまたいで重複することがある（2026-10-08 の実行で確認）。
    scope_out の subproblem_ids も，同じパターン内の対応で付け替える。
    振り直す前の重複と，付け替えた対応を返す（validation に記録する）。
    """
    seen: Dict[str, int] = {}
    for pattern in result.patterns:
        for sp in pattern.subproblems:
            seen[sp.subproblem_id] = seen.get(sp.subproblem_id, 0) + 1
    duplicates = sorted(k for k, v in seen.items() if v > 1)

    changes: List[Dict[str, str]] = []
    counter = 0
    for p_index, pattern in enumerate(result.patterns, start=1):
        new_pid = f"DP-{p_index:03d}"
        if pattern.pattern_id != new_pid:
            changes.append({"kind": "pattern", "from": pattern.pattern_id, "to": new_pid})
            pattern.pattern_id = new_pid
        mapping: Dict[str, str] = {}
        for sp in pattern.subproblems:
            counter += 1
            new_sid = f"SP-{counter:03d}"
            mapping.setdefault(sp.subproblem_id, new_sid)
            if sp.subproblem_id != new_sid:
                changes.append({"kind": "subproblem", "pattern_id": new_pid,
                                "from": sp.subproblem_id, "to": new_sid})
            sp.subproblem_id = new_sid
        for sp in pattern.subproblems:
            for item in sp.scope_out:
                item.subproblem_ids = [mapping.get(i, i) for i in item.subproblem_ids]
    return {"duplicate_ids_in_llm_output": duplicates, "renumbered": changes}


def _squash(text: str) -> str:
    """引用の照合用に，空白・改行を取り除く（全角空白も含む）。"""
    return "".join(str(text).split())


def _ir_item_texts(card: ObjectiveCard) -> Dict[str, str]:
    """引用の照合に使う，IR の項目名ごとの本文（根拠の記述を含む）。"""
    expl = card.all_explanations()
    texts = {
        "target_user": card.target_user + "".join(expl.get("target_user", [])),
        "problem": card.problem + "".join(expl.get("problem", [])),
        "contradiction": card.contradiction + "".join(expl.get("contradiction", [])),
        "objective": card.objective + "".join(expl.get("objective", [])),
        "value": card.value + "".join(expl.get("value", [])),
        "background": card.background,
        "extras": "".join(card.extras),
    }
    return {k: _squash(v) for k, v in texts.items()}


def validate_decomposition(result: ProblemDecompositionResult, card: ObjectiveCard,
                           num_patterns: int, prompt_version: str) -> Dict[str, Any]:
    """分割結果がプロンプトの条件を守ったかを，プログラムで確かめられる範囲で検証する。

    検証の結果は記録するだけで，分割を止めない（LLM 出力の振る舞いを測るため）。
    * 引用: problem / objective / contradiction の quotes は元の IR の同じ項目の本文
      （problem / objective / contradiction そのもの）に，ir_analysis の quote は objective に，
      ir_evidence は指定された項目（根拠の記述を含む）に，viewpoint_evidence は IR 全体に，
      空白を除いて部分文字列として含まれるか
    * 件数: パターン数と，パターンごとの部分問題数
    * 目標の要素: 各パターンで，すべての目標の要素がいずれかの部分問題に割り当てられているか
    """
    items = _ir_item_texts(card)
    whole = "".join(items.values())
    main_text = {
        "problem": _squash(card.problem),
        "objective": _squash(card.objective),
        "contradiction": _squash(card.contradiction),
    }

    checked: List[Dict[str, Any]] = []

    def check(where: str, quote: str, haystack: str) -> None:
        q = _squash(quote)
        checked.append({"where": where, "quote": quote, "ok": bool(q) and q in haystack})

    for el in result.ir_analysis.get("objective_elements", []) if result.ir_analysis else []:
        check(f"ir_analysis/{el.get('id', '')}", el.get("quote", ""), main_text["objective"])
    for pattern in result.patterns:
        for i, quote in enumerate(pattern.viewpoint_evidence):
            check(f"{pattern.pattern_id}/viewpoint_evidence[{i}]", quote, whole)
        for sp in pattern.subproblems:
            label = f"{pattern.pattern_id}/{sp.subproblem_id}"
            for name in ("problem", "objective", "contradiction"):
                for i, quote in enumerate(getattr(sp, name).quotes):
                    check(f"{label}/{name}[{i}]", quote, main_text[name])
            for i, ev in enumerate(sp.ir_evidence):
                check(f"{label}/ir_evidence[{i}]({ev.ir_item})", ev.quote,
                      items.get(ev.ir_item, whole))

    if prompt_version == "legacy":
        lo, hi = LEGACY_MIN_SUBPROBLEMS, LEGACY_MAX_SUBPROBLEMS
    else:
        lo, hi = MIN_SUBPROBLEMS, MAX_SUBPROBLEMS
    per_pattern = {p.pattern_id: len(p.subproblems) for p in result.patterns}

    goal_ids = [el.get("id", "") for el in
                (result.ir_analysis.get("objective_elements", []) if result.ir_analysis else [])]
    coverage: Dict[str, Any] = {}
    if goal_ids:
        for pattern in result.patterns:
            assigned = {g for sp in pattern.subproblems for g in sp.goal_elements}
            coverage[pattern.pattern_id] = {
                "unassigned": [g for g in goal_ids if g not in assigned],
                "unknown_ids": sorted(g for g in assigned if g not in goal_ids),
            }

    return {
        "note": "プログラムで確かめた結果。記録するだけで分割は止めない。",
        "quotes": {
            "total": len(checked),
            "ok": sum(1 for c in checked if c["ok"]),
            "ng": [c for c in checked if not c["ok"]],
        },
        "pattern_count": {"expected": num_patterns, "actual": len(result.patterns),
                          "ok": len(result.patterns) == num_patterns},
        "subproblem_count": {"min": lo, "max": hi, "per_pattern": per_pattern,
                             "ng_patterns": [k for k, v in per_pattern.items()
                                             if not lo <= v <= hi]},
        "goal_coverage": coverage,
    }


def decompose_problem(
    card: ObjectiveCard,
    client,
    config: AppConfig,
    num_patterns: int = 3,
    prompt_version: str = "subir",
) -> ProblemDecompositionResult:
    """IRを問題分割AIエージェントによって複数の部分問題に分解する。

    本研究では，問題分割をAIエージェントの役割として扱う。
    そのため，LLMが利用できない場合に rule-based fallback は行わず，
    設定不足として明示的にエラーを返す。

    処理の流れ:
        1. LLM が使える状態かを確認する（使えなければエラー）
        2. IR からプロンプトを組み立てる
        3. chat_json で問い合わせる（JSON パース失敗時は llm_client 側で再試行）
        4. 出力を ProblemDecompositionResult へ正規化する
        5. ID を振り直し，元の IR から変わらない項目を写し，出力を検証して記録する

    モデルと温度は DECOMPOSITION_MODEL / DECOMPOSITION_TEMPERATURE（config.for_decomposition()）に従う。

    Args:
        card: 問題分割対象の ObjectiveCard
        client: OpenAI互換クライアント
        config: LLM設定
        num_patterns: 生成する問題分割パターン数
        prompt_version: プロンプトの版（subir / legacy）

    Returns:
        ProblemDecompositionResult: 問題分割結果

    Raises:
        ProblemDecompositionError:
            LLM設定不足，LLM実行失敗，または出力スキーマ不正の場合
    """

    # 1. 問題分割はAIエージェントの役割であり，ルールベースでは代替しない。
    #    そのため，LLMが使えない場合はここで明示的に停止する。
    if client is None or config is None or not config.use_llm:
        raise ProblemDecompositionError(
            "問題分割AIエージェントを実行できません。"
            "OPENAI_API_KEY を設定し，LLMを利用できる状態にしてください。"
        )

    if num_patterns < 1:
        raise ProblemDecompositionError(
            "num_patterns は1以上を指定してください。"
        )

    if prompt_version not in PROMPT_VERSIONS:
        raise ProblemDecompositionError(f"不明なプロンプトの版です: {prompt_version}")

    # 2. IR とパターン数からプロンプトを構築する
    system, user = build_prompt(card, num_patterns=num_patterns, prompt_version=prompt_version)
    config = config.for_decomposition()

    # 3. LLM へ問い合わせる（JSON 抽出・再試行は chat_json が担当）
    try:
        data = chat_json(
            client,
            config,
            system,
            user,
        )
    except LLMError as exc:
        raise ProblemDecompositionError(
            f"問題分割AIエージェントの実行に失敗しました: {exc}"
        ) from exc

    # 4. 出力JSONを内部データ構造へ正規化する
    result = _parse_decomposition(data, generator_mode="llm")
    result.model = config.model
    result.temperature = config.temperature
    result.prompt_version = prompt_version

    # 5. ID の振り直し・変わらない項目の引き継ぎ・検証（検証の結果は記録するだけ）
    id_report = renumber_ids(result)
    inherit_ir_fields(result, card)
    validation = validate_decomposition(result, card, num_patterns, prompt_version)
    validation["ids"] = id_report
    result.validation = validation
    return result


def load_decomposition_json(path: str) -> ProblemDecompositionResult:
    """保存済みの問題分割結果（write_decomposition_json の出力）を読み込む。

    問題分割は実行のたびに LLM が作り直すため，同じ分割で後続工程を
    繰り返し実行したい場合（評価実験・動作確認）に使う。
    読み込み時も LLM 出力と同じ正規化（_parse_decomposition）を通す。
    generator_mode はファイルに記録された値を引き継ぐ。

    Raises:
        ProblemDecompositionError: ファイルを読めない，または内容が不正な場合
    """
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as exc:
        raise ProblemDecompositionError(
            f"問題分割結果の JSON を読み込めません: {path}\n  → {exc}"
        ) from exc

    generator_mode = ""
    if isinstance(data, dict):
        generator_mode = str(data.get("generator_mode") or "").strip()

    # ID の振り直しや検証は行わず，保存されたとおりに読む（実験で同じ分割を再利用するため）
    result = _parse_decomposition(data, generator_mode=generator_mode)
    if isinstance(data, dict):
        result.model = str(data.get("model") or "")
        temperature = data.get("temperature")
        result.temperature = float(temperature) if isinstance(temperature, (int, float)) else None
        result.prompt_version = str(data.get("prompt_version") or "")
        if isinstance(data.get("validation"), dict):
            result.validation = data["validation"]
    return result
