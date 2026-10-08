"""
subproblem_keyword_generator.py
===============================
分割パターンの部分問題ごとに，観点（facet）別の検索語・検索式・関連語を生成する
（評価実験の条件 C）。

IR 全体から検索語を作る keyword_generator.py（条件 B）とは別ファイルにして，
両条件の処理をファイル単位で比較・差し替えできるようにしている。

* 入力は部分問題の項目だけ（description・分割軸・linked_ir_items・search_intent・
  constraints）。IR の要約と変換例は渡さない
  （2026-10-05 の確認で，IR 要約と IR 固有の変換例が検索語を部分問題の外へ
  引っぱっていたため。experiments/keyword_scope_check/ を参照）
* 観点の数と名前は LLM に決めさせ，観点名も保存する
* 検索式（AND / OR）は対象（文献 / 特許）・言語・検索の方向・狙いとともに保存する。
  現時点では検索には使わない（特許の検索処理は未実装）
* 制約条件は，抽象化した語（時間制約，夕方など）なら検索語に含めてよい。
  具体的な値（17時退社など）は部分問題の側に残し，文献フィルタリングで使う
* 部分問題ごとに LLM を 1 回呼ぶ。モデルと温度は KEYWORD_MODEL /
  KEYWORD_TEMPERATURE で他の工程と別に指定できる（config.for_keywords()）
* プロンプト条件（--keyword-prompt）を切り替えられる。「納得感」確認実験（2026-10-08、
  experiments/central_concept_check/）で比較するための条件で，既定は base（従来どおり）
    - base: 依頼文 ＋ 部分問題の項目（name なし）
    - P0  : base ＋ name（「問題名」）
    - P1  : P0 ＋ 中心概念の特定・解釈・学術的な言い換えを先に出力させる（1 回の呼び出し）
    - P2  : 2 段階。central_concept_analyzer で中心概念・重要度・根拠を出し，それを入力に生成する
* 問題分割と同じく，ルールベースの代替は持たない。
  LLM が使えない・失敗した場合は SubProblemKeywordError を送出する

返り値:
    KeywordPlan（condition="C"）。各 SubProblemKeywords が pattern_id と
    subproblem_id を持ち，どの検索語がどの部分問題に由来するかをたどれる。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

from central_concept_analyzer import CentralConceptError, analyze_central_concept
from config import AppConfig
from llm_client import LLMError, chat_json
from models import (
    DecompositionPattern,
    KeywordFacet,
    KeywordPlan,
    ObjectiveCard,
    SearchQuery,
    SubProblem,
    SubProblemKeywords,
    interleave_terms,
)


# プロンプトに渡す部分問題の項目（順番どおりに箇条書きにする）と，その見出し
PROMPT_FIELDS: Tuple[str, ...] = (
    "description",
    "decomposition_axis",
    "linked_ir_items",
    "search_intent",
    "constraints",
)
# プロンプト条件と，そのときにプロンプトへ渡す部分問題の項目
PROMPT_VARIANTS = ("base", "P0", "P1", "P2")
_FIELDS_WITH_NAME: Tuple[str, ...] = ("name",) + PROMPT_FIELDS

# P1: 中心概念を先に出力させる指示と，出力スキーマに足す項目
_P1_INSTRUCTION = """- 検索キーワードを作る前に，この問題の中心概念（問題の核になっている概念）を特定し，
  その解釈と学術的な言い換え（日本語・英語）を出力してください。
  そのうえで，中心概念が観点・検索キーワード・検索式に反映されるようにしてください。
"""
_P1_SCHEMA = """  "central_concept": {"concept": "中心概念", "interpretation": "解釈",
                      "academic_paraphrases": {"ja": ["..."], "en": ["..."]}},
"""

_FIELD_LABELS: Dict[str, str] = {
    "name": "問題名",
    "description": "問題の説明",
    "decomposition_axis": "分割軸",
    "linked_ir_items": "対応するIR項目",
    "search_intent": "検索意図",
    "constraints": "制約条件",
}

# 依頼文（指導教員との相談で決めた文面。2026-10-05）
_REQUEST = (
    "以下の問題を解決するためのアイデアを文献データベースや特許情報データベースで"
    "検索したいと思います．そのための検索キーワードを作成してください．"
)

# 部分問題全体として最低限必要な語数（日本語・英語それぞれ）
MIN_TERMS = 3

# 対象・言語の表記ゆれをそろえるための対応表
_TARGET_ALIASES = {
    "文献": "文献", "論文": "文献", "literature": "文献", "paper": "文献", "papers": "文献",
    "特許": "特許", "patent": "特許", "patents": "特許",
}
_LANG_ALIASES = {
    "ja": "ja", "日本語": "ja", "japanese": "ja",
    "en": "en", "英語": "en", "english": "en",
}


class SubProblemKeywordError(Exception):
    """部分問題ごとの検索語生成に関する例外。"""


def _as_terms(value: Any) -> List[str]:
    """LLM 出力の値を，空白を除いた重複なしの語リストに正規化する。"""
    if not isinstance(value, list):
        value = [value] if value else []
    terms = [str(x).strip() for x in value if str(x).strip()]
    # dict.fromkeys は挿入順を保つため，優先順位を崩さずに重複だけ落とせる
    return list(dict.fromkeys(terms))


def _field_text(subproblem: SubProblem, name: str) -> str:
    """部分問題の項目を 1 行の文字列にする（リストは「 / 」でつなぐ）。"""
    value = getattr(subproblem, name)
    if isinstance(value, list):
        return " / ".join(value) or "（なし）"
    return value or "（なし）"


def _format_analysis(analysis: Dict[str, Any]) -> str:
    """P2 の 1 段目の結果を，2 段目のプロンプトに渡す箇条書きにする。"""
    paraphrases = analysis.get("academic_paraphrases") or {}
    lines = [
        f"- 中心概念: {analysis.get('concept', '')}",
        f"- 解釈: {analysis.get('interpretation', '')}",
        f"- 学術的な言い換え（日本語）: {', '.join(paraphrases.get('ja', []) or [])}",
        f"- 学術的な言い換え（英語）: {', '.join(paraphrases.get('en', []) or [])}",
        f"- 重要度: {analysis.get('importance', '')}（{analysis.get('importance_reason', '')}）",
    ]
    return "\n".join(lines)


def _build_prompt(subproblem: SubProblem,
                  fields: Sequence[str] = PROMPT_FIELDS,
                  variant: str = "base",
                  analysis: Optional[Dict[str, Any]] = None) -> Tuple[str, str]:
    """部分問題 1 件の検索語を生成するプロンプト（system, user）を組み立てる。

    依頼文のあとに部分問題の各項目を箇条書きで渡し，出力形式だけを指定する。
    検索語の内容を誘導する例（変換例・検索の方向の具体例）は入れない。
    P1 は中心概念を先に出力させる指示を加え，P2 は 1 段目の分析結果を渡す。
    """
    system = "あなたは文献調査と特許調査に詳しいリサーチャーです。出力はJSONのみとします。"

    items = "\n".join(
        f"- {_FIELD_LABELS.get(f, f)}: {_field_text(subproblem, f)}" for f in fields
    )
    analysis_section = ""
    extra_instruction = ""
    schema_extra = ""
    if variant == "P1":
        extra_instruction = _P1_INSTRUCTION
        schema_extra = _P1_SCHEMA
    elif variant == "P2" and analysis is not None:
        analysis_section = "\n# この問題の中心概念の分析\n" + _format_analysis(analysis) + "\n"
        extra_instruction = "- 上の中心概念の分析を踏まえ，中心概念が観点・検索キーワード・検索式に反映されるようにしてください。\n"

    user = f"""{_REQUEST}

{items}
{analysis_section}
# 作成の条件
- 検索キーワードを観点（facet）ごとに分けてください。観点の数と名前はあなたが決めてください。
- 各観点に，日本語と英語の検索キーワードを付けてください。
- 制約条件は，抽象化した語（例：時間の制約）であれば検索キーワードに含めてかまいません。
  具体的な値（時刻・回数・人数など）は検索キーワードに含めないでください。
- 検索キーワードを AND / OR と括弧で組み合わせた検索式を作ってください。
  文献と特許のそれぞれについて，日本語と英語の検索式を作ってください。
  各検索式には，対象（文献 / 特許），言語（ja / en），検索の方向（どの研究分野・技術分野の方向から探すか），狙い（何を見つけたいか）を付けてください。
- 検索キーワードには入れないものの，言い換えや検索の拡張に使える関連語も挙げてください。
{extra_instruction}
# 出力スキーマ（このJSONのみを出力）
{{
{schema_extra}  "facets": [
    {{"facet": "観点名", "ja": ["..."], "en": ["..."]}}
  ],
  "queries": [
    {{"target": "文献", "lang": "ja", "direction": "検索の方向", "query": "(語1 OR 語2) AND 語3", "aim": "狙い"}}
  ],
  "related_terms": {{"ja": ["..."], "en": ["..."]}}
}}"""

    return system, user


def _parse_facets(value: Any) -> List[KeywordFacet]:
    """facets を KeywordFacet のリストに正規化する。名前か語が無い観点は捨てる。"""
    facets: List[KeywordFacet] = []
    if not isinstance(value, list):
        return facets
    for raw in value:
        if not isinstance(raw, dict):
            continue
        facet = KeywordFacet(
            facet=str(raw.get("facet") or raw.get("name") or "").strip(),
            ja=_as_terms(raw.get("ja")),
            en=_as_terms(raw.get("en")),
        )
        if facet.facet and (facet.ja or facet.en):
            facets.append(facet)
    return facets


def _parse_queries(value: Any) -> List[SearchQuery]:
    """queries を SearchQuery のリストに正規化する。検索式が空のものは捨てる。"""
    queries: List[SearchQuery] = []
    if not isinstance(value, list):
        return queries
    for raw in value:
        if not isinstance(raw, dict):
            continue
        target = str(raw.get("target") or "").strip()
        lang = str(raw.get("lang") or "").strip()
        query = SearchQuery(
            target=_TARGET_ALIASES.get(target.lower(), target),
            lang=_LANG_ALIASES.get(lang.lower(), lang),
            direction=str(raw.get("direction") or "").strip(),
            query=str(raw.get("query") or "").strip(),
            aim=str(raw.get("aim") or "").strip(),
        )
        if query.query:
            queries.append(query)
    return queries


def _parse_related(value: Any) -> Dict[str, List[str]]:
    """related_terms を {"ja": [...], "en": [...]} に正規化する。

    リストで返ってきた場合は，ASCII だけの語を英語，それ以外を日本語とみなす。
    """
    if isinstance(value, dict):
        return {"ja": _as_terms(value.get("ja")), "en": _as_terms(value.get("en"))}
    terms = _as_terms(value)
    return {
        "ja": [t for t in terms if not t.isascii()],
        "en": [t for t in terms if t.isascii()],
    }


def _llm_subproblem_keywords(
    pattern_id: str,
    subproblem: SubProblem,
    client,
    config: AppConfig,
    fields: Sequence[str],
    variant: str = "base",
    card: Optional[ObjectiveCard] = None,
) -> SubProblemKeywords:
    """LLM で部分問題 1 件の観点別検索語・検索式・関連語を生成する。

    観点ごとの語数は切り詰めない（観点の数と語数そのものを比較対象にするため）。
    観点・検索式が無い場合や，語数が下限に満たない場合は失敗として扱う
    （補完のために辞書語などを足すと，LLM 由来の出力ではなくなるため）。
    """
    label = f"{pattern_id}/{subproblem.subproblem_id}"

    # P2 の 1 段目: 中心概念・重要度・根拠を先に出す
    analysis: Optional[Dict[str, Any]] = None
    if variant == "P2":
        if card is None:
            raise SubProblemKeywordError("P2 には IR（card）が必要です。")
        try:
            analysis = analyze_central_concept(subproblem, card, client, config)
        except CentralConceptError as exc:
            raise SubProblemKeywordError(str(exc)) from exc

    system, user = _build_prompt(subproblem, fields, variant, analysis)

    try:
        data = chat_json(client, config, system, user)
    except LLMError as exc:
        raise SubProblemKeywordError(f"{label} の検索語生成に失敗しました: {exc}") from exc

    if not isinstance(data, dict):
        raise SubProblemKeywordError(f"{label} の検索語生成の出力がJSONオブジェクトではありません。")

    facets = _parse_facets(data.get("facets"))
    queries = _parse_queries(data.get("queries"))
    if not facets:
        raise SubProblemKeywordError(f"{label} の出力に有効な観点（facets）がありません。")
    if not queries:
        raise SubProblemKeywordError(f"{label} の出力に有効な検索式（queries）がありません。")

    # 後続工程へ渡す ja / en は，観点をまたいで 1 語ずつ交互に並べる
    # （CiNii は先頭の語から検索するため，最初の観点の語だけが使われるのを防ぐ）
    ja = interleave_terms([f.ja for f in facets])
    en = interleave_terms([f.en for f in facets])
    if len(ja) < MIN_TERMS or len(en) < MIN_TERMS:
        raise SubProblemKeywordError(
            f"{label} の検索語が不足しています"
            f"（ja={len(ja)}語, en={len(en)}語。各 {MIN_TERMS} 語以上が必要）。"
        )

    return SubProblemKeywords(
        pattern_id=pattern_id,
        subproblem_id=subproblem.subproblem_id,
        subproblem_name=subproblem.name,
        ja=ja,
        en=en,
        generator_mode="llm",
        facets=facets,
        queries=queries,
        related_terms=_parse_related(data.get("related_terms")),
        # P1 は出力に含まれる中心概念，P2 は 1 段目の分析結果を保存する
        central_concept=(analysis if variant == "P2"
                         else (data.get("central_concept") or {}) if variant == "P1" else {}),
    )


def generate_subproblem_keywords(
    pattern: DecompositionPattern,
    client=None,
    config: Optional[AppConfig] = None,
    decomposition_source: str = "generated",
    fields: Optional[Sequence[str]] = None,
    variant: str = "base",
    card: Optional[ObjectiveCard] = None,
) -> KeywordPlan:
    """選択した分割パターンの部分問題ごとに検索語を生成する（条件 C）。

    Args:
        pattern: 対象とする分割パターン
        client: OpenAI 互換クライアント（None ならエラー）
        config: LLM 設定（KEYWORD_MODEL / KEYWORD_TEMPERATURE を反映して使う）
        decomposition_source: 分割結果の出どころ（"generated" または JSON のパス）
        fields: プロンプトに渡す部分問題の項目（省略時は variant に応じて決める）
        variant: プロンプト条件（base / P0 / P1 / P2）
        card: 元の IR（P2 の 1 段目で linked_ir_items の記述を渡すために使う）

    Raises:
        SubProblemKeywordError: LLM が使えない場合，または 1 件でも生成に失敗した場合
    """
    # 条件 C はルールベースの代替を持たないため，LLM が無ければここで止める
    if client is None or config is None or not config.use_llm:
        raise SubProblemKeywordError(
            "条件 C の検索語生成には LLM が必要です。"
            "OPENAI_API_KEY を設定し，LLMを利用できる状態にしてください。"
        )

    if not pattern.subproblems:
        raise SubProblemKeywordError(f"分割パターン {pattern.pattern_id} に部分問題がありません。")

    if variant not in PROMPT_VARIANTS:
        raise SubProblemKeywordError(f"不明なプロンプト条件です: {variant}")
    if fields is None:
        fields = PROMPT_FIELDS if variant == "base" else _FIELDS_WITH_NAME

    kw_config = config.for_keywords()
    subproblem_keywords = [
        _llm_subproblem_keywords(pattern.pattern_id, sp, client, kw_config, fields,
                                 variant=variant, card=card)
        for sp in pattern.subproblems
    ]

    return KeywordPlan(
        condition="C",
        model=kw_config.model,
        temperature=kw_config.temperature,
        pattern_id=pattern.pattern_id,
        decomposition_source=decomposition_source,
        prompt_fields=list(fields),
        prompt_variant=variant,
        subproblem_keywords=subproblem_keywords,
    )
