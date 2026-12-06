"""
item_keyword_generator.py
=========================
点検の項目（目標の要素・contradiction の文）ごとに検索語を生成する（S2。2026-12-06 試行）。
docs/23238486_打ち合わせ資料_1130.docx の 5.2「検索の段階」:

    * 検索語の生成には，項目の種類・内容・達成条件・原文の引用（IR の言葉）だけを渡す。
      直接解いた解決策と点検の理由は渡さない（理由には解決策の中身が含まれることが多く，
      検索の前に解決の方向を固定しないため。設計の中心となる考え方 3）。
    * 検索語は項目ごとに作る。部分問題ごとの検索語生成（subproblem_keyword_generator）と
      同じ依頼文・作成の条件・出力の形にし，渡す項目だけを変える。
    * ルールベースの代替は持たない。LLM が使えない・失敗した場合は ItemKeywordError。

モデルと温度は KEYWORD_MODEL / KEYWORD_TEMPERATURE（config.for_keywords()）。
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any, Dict, Tuple

from config import AppConfig
from ir_passthrough import chat_json_recorded, now
from models import interleave_terms
from solution_inspector import KIND_GOAL, KIND_LABELS
from subproblem_keyword_generator import (
    MIN_TERMS,
    _REQUEST,
    _parse_facets,
    _parse_queries,
    _parse_related,
)


class ItemKeywordError(Exception):
    """項目の検索語を生成できないとき（処理の失敗として止める）。"""


# 作成の条件と出力スキーマは subproblem_keyword_generator._build_prompt（base）と同じ文面
_CONDITIONS = """# 作成の条件
- 検索キーワードを観点（facet）ごとに分けてください。観点の数と名前はあなたが決めてください。
- 各観点に，日本語と英語の検索キーワードを付けてください。
- 制約条件は，抽象化した語（例：時間の制約）であれば検索キーワードに含めてかまいません。
  具体的な値（時刻・回数・人数など）は検索キーワードに含めないでください。
- 検索キーワードを AND / OR と括弧で組み合わせた検索式を作ってください。
  文献と特許のそれぞれについて，日本語と英語の検索式を作ってください。
  各検索式には，対象（文献 / 特許），言語（ja / en），検索の方向（どの研究分野・技術分野の方向から探すか），狙い（何を見つけたいか）を付けてください。
- 検索キーワードには入れないものの，言い換えや検索の拡張に使える関連語も挙げてください。

# 出力スキーマ（このJSONのみを出力）
{
  "facets": [
    {"facet": "観点名", "ja": ["..."], "en": ["..."]}
  ],
  "queries": [
    {"target": "文献", "lang": "ja", "direction": "検索の方向", "query": "(語1 OR 語2) AND 語3", "aim": "狙い"}
  ],
  "related_terms": {"ja": ["..."], "en": ["..."]}
}"""


def build_item_keyword_prompt(item: Dict[str, Any]) -> Tuple[str, str]:
    """点検の項目 1 つの検索語を生成する (system, user)。"""
    system = "あなたは文献調査と特許調査に詳しいリサーチャーです。出力はJSONのみとします。"
    lines = [f"- 問題の項目の種類: {KIND_LABELS.get(item['kind'], item['kind'])}",
             f"- 内容: {item['content']}"]
    if item["kind"] == KIND_GOAL:
        lines.append(f"- 達成条件: {' / '.join(item['conditions']) if item['conditions'] else '（なし）'}")
    lines.append(f"- 原文からの引用: {' / '.join(item['quotes']) if item['quotes'] else '（なし）'}")
    user = f"{_REQUEST}\n\n" + "\n".join(lines) + "\n\n" + _CONDITIONS
    return system, user


def generate_item_keywords(item: Dict[str, Any], client, config: AppConfig) -> Dict[str, Any]:
    """項目 1 つの観点別の検索語・検索式・関連語を生成する。config は for_keywords() 済みを渡す。"""
    if client is None or not config.use_llm:
        raise ItemKeywordError("項目の検索語の生成には LLM が必要です。")
    system, user = build_item_keyword_prompt(item)
    started = now()
    data, tries = chat_json_recorded(client, config, system, user)
    if not isinstance(data, dict):
        raise ItemKeywordError(f"項目 {item['id']} の検索語の出力を JSON として読めませんでした。")
    facets = _parse_facets(data.get("facets"))
    queries = _parse_queries(data.get("queries"))
    if not facets or not queries:
        raise ItemKeywordError(f"項目 {item['id']} の出力に観点（facets）か検索式（queries）がありません。")
    ja = interleave_terms([f.ja for f in facets])
    en = interleave_terms([f.en for f in facets])
    if len(ja) < MIN_TERMS or len(en) < MIN_TERMS:
        raise ItemKeywordError(f"項目 {item['id']} の検索語が不足しています（ja={len(ja)}, en={len(en)}）。")
    return {"item_id": item["id"], "model": config.model, "ja": ja, "en": en,
            "facets": [asdict(f) for f in facets],
            "queries": [asdict(q) for q in queries],
            "related_terms": _parse_related(data.get("related_terms")),
            "json_tries": tries, "started_at": started, "finished_at": now()}
