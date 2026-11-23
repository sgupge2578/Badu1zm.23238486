"""
models.py
=========
発散モジュールで扱うデータ構造を定義する。

依頼仕様では pydantic もしくは dataclasses のいずれでもよいとされている。
ここでは追加依存やバージョン差異の影響を避けるため、標準ライブラリの
dataclasses を採用する。各データクラスには JSON 化のための ``to_dict`` を
用意し、出力スキーマ（依頼書の JSON 形式）にそのまま対応させる。

中心となる設計思想:
    * IR を中心入力として扱う（ObjectiveCard / IRRecord）
    * 外部情報源は補助的な発散材料として扱う（Source / IdeaSeed）
    * 各企画案には対応 IR 項目（LinkedIRItem）と参照外部情報源を必ず保持する
    * 後続の評価・収束モジュールへ接続できる JSON へ落とせるようにする
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional


# --------------------------------------------------------------------------- #
# IR（中間表現）
# --------------------------------------------------------------------------- #
@dataclass
class ObjectiveCard:
    """IR の中核となる objective_card。

    実 IR ファイル（IR_1215.jsonl）では説明配列のキーが
    ``*_root_explanation``（例: ``problem_root_explanation``）になっている。
    一方で依頼書の想定スキーマでは ``*_explanation`` だった。
    どちらの命名でも読み込めるよう、ir_loader 側で吸収してこの構造に詰める。
    欠損キーは空文字 / 空配列で初期化する。
    """

    target_user: str = ""
    problem: str = ""
    contradiction: str = ""
    objective: str = ""
    value: str = ""
    background: str = ""
    extras: List[str] = field(default_factory=list)

    # 各要素の根拠・背景（*_explanation / *_root_explanation を吸収）
    target_user_explanation: List[str] = field(default_factory=list)
    problem_explanation: List[str] = field(default_factory=list)
    contradiction_explanation: List[str] = field(default_factory=list)
    objective_explanation: List[str] = field(default_factory=list)
    value_explanation: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """全フィールドを dict 化する（JSON 出力・デバッグ用）。"""
        return asdict(self)

    def summary_dict(self) -> Dict[str, str]:
        """出力 JSON の ``input_ir_summary`` に対応する要約辞書。"""
        # 根拠（explanation）は含めず、企画案の由来をたどるのに必要な主要 5 項目だけを返す
        return {
            "target_user": self.target_user,
            "problem": self.problem,
            "contradiction": self.contradiction,
            "objective": self.objective,
            "value": self.value,
        }

    def all_explanations(self) -> Dict[str, List[str]]:
        """プロンプトへ渡す根拠（explanations）をまとめて返す。"""
        return {
            "target_user": self.target_user_explanation,
            "problem": self.problem_explanation,
            "contradiction": self.contradiction_explanation,
            "objective": self.objective_explanation,
            "value": self.value_explanation,
        }


@dataclass
class IRRecord:
    """IR ファイル 1 件分のレコード。"""

    session_id: str = ""
    stage: str = ""
    revision: Any = None
    objective_card: ObjectiveCard = field(default_factory=ObjectiveCard)
    # 元の生 dict（後続工程で追加情報が必要になった場合のため保持）
    raw: Dict[str, Any] = field(default_factory=dict)

    def info_score(self) -> int:
        """情報量スコア。stage=evidence が無いとき最有力 IR の選定に使う。

        objective_card の主要テキスト長と説明配列の件数から大まかに算出する。
        """
        oc = self.objective_card
        # 主要テキストの合計文字数を基礎点にする
        text_len = sum(
            len(t or "")
            for t in (
                oc.target_user,
                oc.problem,
                oc.contradiction,
                oc.objective,
                oc.value,
                oc.background,
            )
        )
        # 根拠が付いている IR ほど後段で使いやすいので、件数に重み（20 点）を掛けて加算する
        expl_count = sum(len(v) for v in oc.all_explanations().values())
        return text_len + expl_count * 20 + len(oc.extras) * 10


# --------------------------------------------------------------------------- #
# 問題分割
# --------------------------------------------------------------------------- #
@dataclass
class IRField:
    """部分問題の IR 項目（problem / objective / contradiction）1 つ分。

    content は部分問題に合わせて LLM が書いた内容，quotes はその根拠として
    元の IR の同じ項目から一字一句そのまま抜き出した引用（検証の対象）。
    """

    content: str = ""
    quotes: List[str] = field(default_factory=list)


@dataclass
class ScopeItem:
    """部分問題で扱わないこと（scope_out）の 1 項目。

    同じパターン内の他の部分問題と扱う内容が重なる場合は，
    重なる部分問題の ID を subproblem_ids に持つ（重なりは禁止せず明示させる）。
    """

    content: str = ""
    subproblem_ids: List[str] = field(default_factory=list)


@dataclass
class IREvidence:
    """部分問題の根拠となる IR の記述（項目名と，原文そのままの引用）。"""

    ir_item: str = ""
    quote: str = ""


@dataclass
class SubProblem:
    """IRから分割された部分問題を表す。

    1つのIRには複数の問題が含まれるため，検索・種抽出・企画生成の単位として
    部分問題を明示的に保持する。

    プロンプト subir（2026-10-15〜）では，部分問題を元の IR と同じ項目名を持つ
    「小さな IR」として出力させる（problem / objective / contradiction）。
    target_user・value・background は部分問題で変わらないため，LLM には書かせず
    コードで元の IR から引き継ぐ。これにより，後段（中心概念の抽出・検索語生成）を
    条件 B（元の IR）と条件 C（分割された IR）で同じ処理にできる。
    旧プロンプト（legacy）の出力や保存済みの分割結果では，これらの項目は空になる。
    """

    subproblem_id: str = ""
    name: str = ""
    description: str = ""
    decomposition_axis: str = ""
    # この部分問題がIRのどの項目（problem / objective など）に対応するか
    linked_ir_items: List[str] = field(default_factory=list)
    # この部分問題を解決するために，どんな文献・特許を探したいか
    search_intent: str = ""
    # IRに書かれた外部の制約（時間・人手・費用など）。subir では守りたい価値は含めない
    constraints: List[str] = field(default_factory=list)

    # ---- 以下は subir で追加した項目（小さな IR としての項目） ----
    # 元の IR から引き継ぐ項目（LLM には書かせない）
    target_user: str = ""
    value: str = ""
    background: str = ""
    # 部分問題に合わせて LLM が書く IR 項目（内容と，元の IR の原文からの引用）
    problem: IRField = field(default_factory=IRField)
    objective: IRField = field(default_factory=IRField)
    contradiction: IRField = field(default_factory=IRField)
    # 割り当てた目標の要素（ProblemDecompositionResult.ir_analysis の ID）
    goal_elements: List[str] = field(default_factory=list)
    # 扱うこと / 扱わないこと（はみ出しの判定で照合する範囲）
    scope_in: List[str] = field(default_factory=list)
    scope_out: List[ScopeItem] = field(default_factory=list)
    # 根拠となる IR の記述（原文そのままの引用）
    ir_evidence: List[IREvidence] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """部分問題を dict 化する（JSON 出力用）。"""
        return asdict(self)

    def as_ir_dict(self) -> Dict[str, str]:
        """部分問題を，元の IR と同じ項目名の dict（小さな IR）として返す。

        後段（中心概念の抽出・検索語生成）に元の IR と同じ形で渡すために使う。
        """
        return {
            "target_user": self.target_user,
            "problem": self.problem.content,
            "contradiction": self.contradiction.content,
            "objective": self.objective.content,
            "value": self.value,
            "background": self.background,
        }


@dataclass
class DecompositionPattern:
    """IRの問題分割パターンを表す。

    問題分割は1通りではないため，時間制約中心・心理的負担中心・家族分担中心など，
    複数の分割案を保持する。
    """

    pattern_id: str = ""
    pattern_name: str = ""
    viewpoint: str = ""
    reason: str = ""
    subproblems: List[SubProblem] = field(default_factory=list)
    # subir: この観点を選んだ根拠となる IR の記述（原文そのままの引用）
    viewpoint_evidence: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """分割パターンを dict 化する（部分問題も再帰的に dict 化する）。"""
        d = asdict(self)
        # asdict はネストした dataclass も dict 化するが，
        # 各 SubProblem.to_dict() を明示的に通して変換規則を1か所に揃える
        d["subproblems"] = [sp.to_dict() for sp in self.subproblems]
        return d


# ir_analysis（分割エージェントの作業メモ）の性質を出力に明記するための説明文
IR_ANALYSIS_NOTE = (
    "分割エージェントが，目標の要素を部分問題に割り当てるために objective を読み取った"
    "作業メモ。評価に使う中心概念（ルールで取り出し，人が確定するもの）とは別物であり，"
    "評価の基準には使わない。"
)


@dataclass
class ProblemDecompositionResult:
    """問題分割エージェントの出力全体を表す。"""

    patterns: List[DecompositionPattern] = field(default_factory=list)
    generator_mode: str = ""
    # 分割に使ったモデル・温度（None は API の既定値）・プロンプトの版（legacy / subir）
    model: str = ""
    temperature: Optional[float] = None
    prompt_version: str = ""
    # subir: 分割エージェントによる objective の要素の読み取り（作業メモ）。
    # 目標の要素を部分問題に割り当てるためのもので，評価の中心概念ではない（IR_ANALYSIS_NOTE）
    ir_analysis: Dict[str, Any] = field(default_factory=dict)
    # 出力の検証結果（引用・件数・ID・目標の要素の割り当て）。problem_decomposer が付ける
    validation: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """問題分割結果全体を dict 化する（JSON 出力用）。"""
        d: Dict[str, Any] = {
            "generator_mode": self.generator_mode,
            "model": self.model,
            "temperature": self.temperature,
            "prompt_version": self.prompt_version,
        }
        if self.ir_analysis:
            d["ir_analysis"] = self.ir_analysis
        d["patterns"] = [p.to_dict() for p in self.patterns]
        if self.validation:
            d["validation"] = self.validation
        return d


# --------------------------------------------------------------------------- #
# 問題分割（第2版。problem_decomposer_v2）
# --------------------------------------------------------------------------- #
# 第2版の変更点（フラグ）ごとに，出力に加わる項目。無効にしたフラグの項目は to_dict() で出さない
# （すべて無効のとき，出力スキーマが第1版と同じになるようにするため）
V2_SUBPROBLEM_FIELDS: Dict[str, List[str]] = {
    "c2": ["overlaps"],
    "c4": ["subproblem_type", "related_subproblem_ids"],
    "c5": ["contradiction_note"],
    "c6": ["quote_sources"],
}
V2_PATTERN_FIELDS: Dict[str, List[str]] = {
    "c3": ["division_basis", "difference_from_others"],
}


@dataclass
class OverlapItem:
    """第2版（C2）: 同じパターンの他の部分問題と，実際に両方で扱う内容。"""

    subproblem_id: str = ""
    content: str = ""


@dataclass
class QuoteSource:
    """第2版（C6）: 1 つの引用と，その引用元の IR 項目（プログラムで照合した結果）。

    location は引用が見つかった場所（"text"＝項目の本文 / "explanation"＝根拠の記述 / ""＝見つからない）。
    status は "ok"（指定した項目で見つかった）または "ng"。also_in は指定した項目のほかに
    同じ文字列を含む項目，found_in は指定した項目で見つからなかったときに見つかった項目。
    """

    where: str = ""
    ir_item: str = ""
    quote: str = ""
    location: str = ""
    status: str = ""
    also_in: List[str] = field(default_factory=list)
    found_in: List[str] = field(default_factory=list)


@dataclass
class SubProblemV2(SubProblem):
    """第2版の部分問題。第1版の項目に，フラグごとの項目を加える。"""

    # C4: "regular"（通常の部分問題）/ "integration"（統合課題）
    subproblem_type: str = ""
    # C4: 統合課題で調整が必要な通常の部分問題の ID（根拠を示すため。依存関係ではない）
    related_subproblem_ids: List[str] = field(default_factory=list)
    # C2: 実際に両方で扱う内容（scope_out は ID を持たない「扱わないこと」だけになる）
    overlaps: List[OverlapItem] = field(default_factory=list)
    # C5: contradiction の文を当てはめるための解釈（後段の処理には渡さない）
    contradiction_note: str = ""
    # C6: 引用ごとの引用元の IR 項目（linked_ir_items はここから導出する）
    quote_sources: List[QuoteSource] = field(default_factory=list)

    @property
    def is_integration(self) -> bool:
        return self.subproblem_type == "integration"


@dataclass
class DecompositionPatternV2(DecompositionPattern):
    """第2版の分割パターン。"""

    # C3: 分け方の基準と，他のパターンとの実質的な違い
    division_basis: str = ""
    difference_from_others: str = ""
    # C6: viewpoint_evidence を {ir_item, quote} の組で持つ（viewpoint_evidence には quote だけを写す）
    viewpoint_evidence_items: List[IREvidence] = field(default_factory=list)


@dataclass
class ProblemDecompositionResultV2(ProblemDecompositionResult):
    """第2版の問題分割結果。flags（V2Flags の dict）に従って出力の項目を選ぶ。"""

    flags: Dict[str, bool] = field(default_factory=dict)
    # IRW: 問題分割の後の IR（v2。ir_decomposed.json に保存するもの）。to_dict には含めない
    ir_record: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        d = super().to_dict()
        on = {k for k, v in self.flags.items() if v}
        drop_sp = [f for k, fs in V2_SUBPROBLEM_FIELDS.items() if k not in on for f in fs]
        drop_p = [f for k, fs in V2_PATTERN_FIELDS.items() if k not in on for f in fs]
        for pattern, pd in zip(self.patterns, d["patterns"]):
            items = pd.pop("viewpoint_evidence_items", [])
            if "c6" in on:
                pd["viewpoint_evidence"] = items
            for f in drop_p:
                pd.pop(f, None)
            for sd in pd["subproblems"]:
                for f in drop_sp:
                    sd.pop(f, None)
        # フラグはメタ情報として prompt_version の直後に置く
        out: Dict[str, Any] = {}
        for k, v in d.items():
            out[k] = v
            if k == "prompt_version":
                out["v2_flags"] = dict(self.flags)
        return out


# --------------------------------------------------------------------------- #
# 検索語
# --------------------------------------------------------------------------- #
@dataclass
class KeywordFacet:
    """検索語の観点（facet）1 つ分。観点名は LLM が決める。"""

    facet: str = ""
    ja: List[str] = field(default_factory=list)
    en: List[str] = field(default_factory=list)


@dataclass
class SearchQuery:
    """AND / OR で組み立てた検索式 1 本。

    現時点では保存するだけで，検索には使わない（CiNii は 1 語ずつ検索している）。
    """

    target: str = ""     # "文献" / "特許"
    lang: str = ""       # "ja" / "en"
    direction: str = ""  # 検索の方向（研究分野・技術分野など。LLM が決める）
    query: str = ""      # 例: (家事負担 OR 家事時間) AND 共働き
    aim: str = ""        # この検索式で何を見つけたいか


@dataclass
class SubProblemKeywords:
    """部分問題 1 件から生成した検索語。

    どの検索語がどの部分問題に由来するかを後からたどれるよう，
    pattern_id と subproblem_id の組で部分問題と対応づける。
    （subproblem_id はパターンをまたいで重複し得るため，pattern_id も必ず持つ）

    ja / en は facets の語を観点をまたいで交互に並べたもの（重複なし）。
    後続工程との互換のために持つ派生値で，元のデータは facets である。
    """

    pattern_id: str = ""
    subproblem_id: str = ""
    subproblem_name: str = ""
    ja: List[str] = field(default_factory=list)
    en: List[str] = field(default_factory=list)
    generator_mode: str = ""  # "llm"（条件 C はルールベース代替を持たない）
    facets: List[KeywordFacet] = field(default_factory=list)
    queries: List[SearchQuery] = field(default_factory=list)
    # 検索語には入れないが，言い換えや検索の拡張に使える語
    related_terms: Dict[str, List[str]] = field(default_factory=dict)
    # プロンプト条件 P1 / P2 で LLM が示した中心概念（解釈・言い換え・重要度・根拠）
    central_concept: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """部分問題の検索語を dict 化する（JSON 出力用）。"""
        return asdict(self)

    def as_keyword_dict(self) -> Dict[str, List[str]]:
        """既存工程が受け取る {"ja": [...], "en": [...]} 形式で返す。"""
        return {"ja": list(self.ja), "en": list(self.en)}


def interleave_terms(lists: List[List[str]]) -> List[str]:
    """複数の語リストを先頭から 1 語ずつ交互に並べ，重複を除いて返す。

    例: [[a1, a2], [b1, b2, b3]] → [a1, b1, a2, b2, b3]
    """
    merged: List[str] = []
    longest = max((len(x) for x in lists), default=0)
    for i in range(longest):
        for terms in lists:
            if i < len(terms) and terms[i] not in merged:
                merged.append(terms[i])
    return merged


@dataclass
class KeywordPlan:
    """検索語生成の結果全体（条件 B / C 共通）。

    * 条件 B: IR 全体から生成した検索語を ir_keywords に持つ
    * 条件 C: 選択した分割パターンの部分問題ごとの検索語を subproblem_keywords に持つ
    後続工程（CiNii 検索・種抽出・企画案生成）へは downstream_keywords() の形式で渡す。
    出力 JSON では同じ値を downstream_keywords に，その説明を downstream_keywords_note に書く
    （2026-10-12 以前の出力では，このキーは merged という名前だった）。
    """

    condition: str = ""  # "B" / "C"
    # 検索語の生成に使ったモデルと温度（None は API の既定値）。試行の比較に使う
    model: str = ""
    temperature: Optional[float] = None
    # 条件 C のときだけ使う。どの分割パターンを選んだか，分割結果をどこから得たか
    pattern_id: str = ""
    decomposition_source: str = ""  # "generated" または読み込んだ JSON のパス
    # 条件 C でプロンプトに渡した部分問題の項目名と，プロンプト条件（base / P0 / P1 / P2）
    prompt_fields: List[str] = field(default_factory=list)
    prompt_variant: str = ""
    ir_keywords: Dict[str, List[str]] = field(default_factory=dict)
    subproblem_keywords: List[SubProblemKeywords] = field(default_factory=list)

    def downstream_keywords(self) -> Dict[str, List[str]]:
        """後続工程に渡す {"ja": [...], "en": [...]} を返す。

        条件 B では ir_keywords をそのまま返す（検索語の組が 1 つしかないため）。

        条件 C では部分問題をまたいで 1 語ずつ交互に並べる（各部分問題の ja / en は
        観点別の語を観点をまたいで交互に並べたもの）。
        CiNii 検索は先頭から --cinii-queries 語しか使わないため，単純に連結すると
        最初の部分問題の語だけが検索されてしまうのを防ぐ。
        """
        if self.condition != "C":
            return {
                "ja": list(self.ir_keywords.get("ja", [])),
                "en": list(self.ir_keywords.get("en", [])),
            }
        return {
            "ja": interleave_terms([k.ja for k in self.subproblem_keywords]),
            "en": interleave_terms([k.en for k in self.subproblem_keywords]),
        }

    def downstream_keywords_note(self) -> str:
        """downstream_keywords と他の項目の関係の説明（出力を読む人のため）。"""
        if self.condition != "C":
            return ("後続工程（文献検索・アイデアの種抽出・企画案生成）に渡した検索語。"
                    "条件 B では ir_keywords と同じ（検索語の組が 1 つしかないため）。")
        return ("後続工程（文献検索・アイデアの種抽出・企画案生成）に渡した検索語。"
                "条件 C では ir_keywords は使わず空になる。subproblem_keywords の各部分問題の"
                "ja / en を，部分問題をまたいで 1 語ずつ交互に並べたもの"
                "（CiNii 検索は先頭から --cinii-queries 語だけを使うため）。")

    def to_dict(self) -> Dict[str, Any]:
        """検索語生成の結果全体を dict 化する（JSON 出力用）。"""
        return {
            "condition": self.condition,
            "model": self.model,
            "temperature": self.temperature,
            "pattern_id": self.pattern_id,
            "decomposition_source": self.decomposition_source,
            "prompt_fields": self.prompt_fields,
            "prompt_variant": self.prompt_variant,
            "ir_keywords": self.ir_keywords,
            "subproblem_keywords": [k.to_dict() for k in self.subproblem_keywords],
            "downstream_keywords": self.downstream_keywords(),
            "downstream_keywords_note": self.downstream_keywords_note(),
        }


# --------------------------------------------------------------------------- #
# 外部情報源
# --------------------------------------------------------------------------- #
@dataclass
class Source:
    """外部情報源（文献・特許）1 件。"""

    source_id: str = ""
    source_type: str = ""  # CiNii / Scopus / Patent
    title: str = ""
    abstract: str = ""
    keywords: str = ""
    url: str = ""

    @property
    def search_text(self) -> str:
        """title + abstract + keywords を結合した検索・発散用テキスト。"""
        # 抄録が無い文献も多いため、空の項目は除いて結合する
        parts = [self.title, self.abstract, self.keywords]
        return " / ".join(p for p in parts if p)

    def to_dict(self) -> Dict[str, Any]:
        """外部情報源を dict 化する（JSON 出力用）。"""
        return asdict(self)


# --------------------------------------------------------------------------- #
# アイデアの種
# --------------------------------------------------------------------------- #
@dataclass
class IdeaSeed:
    """外部情報源または部分問題から抽出した「アイデアの種」。

    現時点では既存の idea_seed_extractor.py との互換性を保つため，
    旧形式の idea_seed も保持する。
    今後，部分問題単位の種抽出に移行する際に，
    source_finding / design_hint / possible_software_function を主に使う。
    """

    seed_id: str = ""
    pattern_id: str = ""
    subproblem_id: str = ""

    source_id: str = ""
    source_title: str = ""
    source_type: str = ""

    # 既存の idea_seed_extractor.py / idea_generator.py との互換用
    idea_seed: str = ""

    # 新方針用：文献知見 → 設計ヒント → 機能候補
    source_finding: str = ""
    design_hint: str = ""
    possible_software_function: str = ""

    related_ir_item: str = ""
    confidence: str = ""
    failure_note: str = ""

    def to_dict(self) -> Dict[str, Any]:
        """アイデアの種を dict 化する（JSON 出力用）。"""
        return asdict(self)


# --------------------------------------------------------------------------- #
# 企画案
# --------------------------------------------------------------------------- #
@dataclass
class LinkedIRItem:
    """企画案が対応する IR 項目と、その反映先。"""

    ir_key: str = ""
    ir_text: str = ""
    reflection: str = ""

    def to_dict(self) -> Dict[str, Any]:
        """対応 IR 項目を dict 化する（JSON 出力用）。"""
        return asdict(self)


@dataclass
class Idea:
    """生成されたソフトウェア企画案 1 件。依頼書の出力スキーマに対応。"""

    idea_id: str = ""
    concept_name: str = ""
    concept_summary: str = ""
    target_user: str = ""
    main_features: List[str] = field(default_factory=list)
    solved_problem: str = ""
    handled_contradiction: str = ""
    provided_value: str = ""
    source_type: str = ""
    source_ids: List[str] = field(default_factory=list)
    source_titles: List[str] = field(default_factory=list)
    idea_seed: str = ""
    # どの種・どの部分問題を組み合わせて作った案かをたどるための情報
    seed_ids: List[str] = field(default_factory=list)
    covered_subproblem_ids: List[str] = field(default_factory=list)
    combination_reason: str = ""
    linked_ir_items: List[LinkedIRItem] = field(default_factory=list)
    trace_reason: str = ""
    novelty_reason: str = ""
    feasibility_note: str = ""
    risks: List[str] = field(default_factory=list)

    # 発散観点（どの観点で出した案かを保持。後続の収束で多様性確認に使える）
    perspective: str = ""

    def to_dict(self) -> Dict[str, Any]:
        """企画案を dict 化する（対応 IR 項目も再帰的に dict 化する）。"""
        d = asdict(self)
        # linked_ir_items は asdict で既に dict 化されるが、明示しておく
        # （LinkedIRItem 以外が混入していた場合もそのまま通す）
        d["linked_ir_items"] = [li.to_dict() if isinstance(li, LinkedIRItem) else li
                                 for li in self.linked_ir_items]
        return d


@dataclass
class IdeaEvaluation:
    """生成された企画案を評価エージェントが評価した結果。"""

    idea_id: str = ""
    traceability_score: int = 0
    subproblem_coverage_score: int = 0
    evidence_usage_score: int = 0
    feasibility_score: int = 0
    novelty_score: int = 0
    diversity_score: int = 0
    overall_score: float = 0.0
    strengths: List[str] = field(default_factory=list)
    weaknesses: List[str] = field(default_factory=list)
    improvement_suggestions: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """評価結果を dict 化する（JSON 出力用）。"""
        return asdict(self)


@dataclass
class GeneratedIdeas:
    """発散モジュールの最終成果物。

    生成された企画案だけでなく，問題分割，アイデアの種，評価結果も保持する。
    これにより，IRから企画案が生成されるまでの過程を後から確認できる。
    """

    session_id: str = ""
    generated_at: str = ""
    input_ir_summary: Dict[str, str] = field(default_factory=dict)
    ideas: List[Idea] = field(default_factory=list)

    # 試行ログ用ID
    trial_id: str = ""

    # 評価実験の条件（"B" / "C"）と，検索語生成の結果全体（部分問題との対応を含む）
    condition: str = ""
    keyword_plan: Dict[str, Any] = field(default_factory=dict)

    # 問題分割結果
    decomposition: Dict[str, Any] = field(default_factory=dict)

    # アイデアの種
    seeds: List[IdeaSeed] = field(default_factory=list)

    # 評価結果
    evaluations: List[IdeaEvaluation] = field(default_factory=list)

    # 補助情報（後続工程やデバッグ用。出力 JSON には含めるが評価モジュールは無視可）
    # keywords は後続工程へ実際に渡した形式（KeywordPlan.downstream_keywords() の結果）
    keywords: Dict[str, List[str]] = field(default_factory=dict)
    used_source_type: str = ""
    generator_mode: str = ""  # "llm" / "rule-based"
    # 指定したモデル名 → API の応答に入っていた実際のモデルの識別子（LLM を使わなければ空）
    llm_response_models: Dict[str, List[str]] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """成果物全体を出力 JSON のスキーマどおりの dict に変換する。

        キーの並びが出力 JSON の並びになるため，
        「入力(IR) → 過程(分割・種) → 結果(企画案・評価)」の順で並べ，
        生成過程を追いやすくしている。
        """
        return {
            "session_id": self.session_id,
            "generated_at": self.generated_at,
            "trial_id": self.trial_id,
            "condition": self.condition,
            "generator_mode": self.generator_mode,
            "llm_response_models": self.llm_response_models,
            "used_source_type": self.used_source_type,
            "keywords": self.keywords,
            "keyword_plan": self.keyword_plan,
            "input_ir_summary": self.input_ir_summary,
            "decomposition": self.decomposition,
            "seeds": [seed.to_dict() for seed in self.seeds],
            "ideas": [idea.to_dict() for idea in self.ideas],
            "evaluations": [ev.to_dict() for ev in self.evaluations],
        }
