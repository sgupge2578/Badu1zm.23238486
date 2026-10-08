"""
central_concept_analyzer.py
===========================
部分問題 1 件の中心概念を特定し，その重要度と根拠を出力する
（検索語生成のプロンプト条件 P2 の 1 段目）。

検索語を作る前に，部分問題の核になっている概念を LLM に明示させ，
それが IR のどの記述に支えられているかを対応づける。
2 段目（subproblem_keyword_generator の P2）は，この結果を入力に検索語を作る。

* 入力: 部分問題の項目（name を含む）と，linked_ir_items が指す IR 項目の本文・根拠
  （それ以外の IR 項目と変換例は渡さない）
* 出力: 中心概念・解釈・学術的な言い換え・重要度・根拠（IR 記述との対応）
* ルールベースの代替は持たない（失敗時は CentralConceptError）
"""

from __future__ import annotations

from typing import Any, Dict, List

from config import AppConfig
from llm_client import LLMError, chat_json
from models import ObjectiveCard, SubProblem


class CentralConceptError(Exception):
    """中心概念の特定に関する例外。"""


# linked_ir_items のキー → (IR の本文の属性名, 根拠の属性名)
_IR_ITEMS = {
    "target_user": ("target_user", "target_user_explanation"),
    "problem": ("problem", "problem_explanation"),
    "contradiction": ("contradiction", "contradiction_explanation"),
    "objective": ("objective", "objective_explanation"),
    "value": ("value", "value_explanation"),
}


def _format_linked_ir(card: ObjectiveCard, linked: List[str]) -> str:
    """linked_ir_items が指す IR 項目の本文と根拠を箇条書きにする。"""
    lines: List[str] = []
    for key in linked:
        if key not in _IR_ITEMS:
            continue
        text_attr, expl_attr = _IR_ITEMS[key]
        lines.append(f"- {key}: {getattr(card, text_attr)}")
        for expl in getattr(card, expl_attr):
            lines.append(f"  - 根拠: {expl}")
    return "\n".join(lines) or "（対応する IR 項目なし）"


def _subproblem_items(subproblem: SubProblem) -> str:
    """部分問題の項目（name を含む）を箇条書きにする。"""
    return "\n".join([
        f"- 問題名: {subproblem.name}",
        f"- 問題の説明: {subproblem.description}",
        f"- 分割軸: {subproblem.decomposition_axis}",
        f"- 対応するIR項目: {' / '.join(subproblem.linked_ir_items) or '（なし）'}",
        f"- 検索意図: {subproblem.search_intent}",
        f"- 制約条件: {' / '.join(subproblem.constraints) or '（なし）'}",
    ])


def analyze_central_concept(
    subproblem: SubProblem,
    card: ObjectiveCard,
    client,
    config: AppConfig,
) -> Dict[str, Any]:
    """部分問題の中心概念・解釈・言い換え・重要度・根拠を LLM で出力する。

    Returns:
        {"concept", "interpretation", "academic_paraphrases": {"ja", "en"},
         "importance", "importance_reason", "evidence": [{"ir_item", "ir_text", "correspondence"}]}
    """
    system = "あなたは要求工学と文献調査に詳しいリサーチャーです。出力はJSONのみとします。"
    user = f"""次の問題について，検索キーワードを作る前の分析をしてください．

# 問題
{_subproblem_items(subproblem)}

# 対応するIR項目の記述（利用者の問題意識）
{_format_linked_ir(card, subproblem.linked_ir_items)}

# 指示
- この問題の中心概念（問題の核になっている概念）を 1 つ特定してください。
- その中心概念を，利用者の記述に即してどう解釈するかを説明してください。
- 文献検索で使える学術的な言い換えを，日本語と英語で挙げてください。
- この問題を解決するうえでの中心概念の重要度（高 / 中 / 低）と，その理由を示してください。
- 根拠として，上の IR 項目の記述のうち中心概念に対応する箇所を引用し，どう対応するかを説明してください。

# 出力スキーマ（このJSONのみを出力）
{{
  "concept": "中心概念",
  "interpretation": "解釈",
  "academic_paraphrases": {{"ja": ["..."], "en": ["..."]}},
  "importance": "高",
  "importance_reason": "理由",
  "evidence": [
    {{"ir_item": "contradiction", "ir_text": "引用した記述", "correspondence": "対応の説明"}}
  ]
}}"""

    try:
        data = chat_json(client, config, system, user)
    except LLMError as exc:
        raise CentralConceptError(
            f"{subproblem.subproblem_id} の中心概念の特定に失敗しました: {exc}") from exc
    if not isinstance(data, dict) or not str(data.get("concept") or "").strip():
        raise CentralConceptError(f"{subproblem.subproblem_id} の出力に中心概念がありません。")
    return data
