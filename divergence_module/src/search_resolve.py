"""
search_resolve.py
=================
試行中の流れの S2（検索・解き直し・点検）。2026-12-06〜。
docs/research_context.md の「試行中の方針」，docs/23238486_打ち合わせ資料_1130.docx の 5.2。

    1. 対象の項目（通常は △ の項目。案 B の比較実験ではすべての項目）ごとに検索語を作る
       （item_keyword_generator。入力は項目の内容・達成条件・引用だけ）。
    2. 項目ごとに CiNii を検索する（source_fetcher.fetch_cinii_sources。1 語ずつ・キャッシュあり）。
       同じ項目の中では CRID で重複を除き，項目をまたいだ重複は除かない（どの項目の検索で
       取れたかを残す。2026-11-23 の決めごと）。
    3. 項目ごとに，取れた文献からアイデアの種を作る（idea_seed_extractor の LLM 抽出）。
       注意: この抽出は，LLM が種を出さなかった文献をルールベースの種で補う（既存の処理のまま）。
    4. どの項目でも文献が 0 件なら，解き直さずに終える（resolved=False）。
    5. 種をもとに解決策全体を解き直し（direct_solver。種の節を加えたプロンプト），
       すべての項目を点検し直す（solution_inspector）。

検索は各項目で 1 回だけ行う。
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any, Dict, List, Optional

from config import AppConfig
from direct_solver import solution_text, solve_directly
from idea_seed_extractor import _llm_seeds
from ir_loader import normalize_objective_card
from ir_passthrough import now
from item_keyword_generator import generate_item_keywords
from llm_client import LLMError
from solution_inspector import best_candidate, inspect_solution

CINII_DEFAULTS = {"num_queries": 4, "per_query_count": 10, "max_sources": 12}


class SearchResolveError(Exception):
    """S2 の処理の失敗（エラーで止める）。"""


def fetch_for_item(keywords: Dict[str, Any], appid: str, cache_dir: str,
                   cinii: Optional[Dict[str, int]] = None) -> List[Any]:
    """項目 1 つの検索語で CiNii を検索する（日本語の語を先に，上位 num_queries 語）。"""
    from source_fetcher import fetch_cinii_sources
    opts = dict(CINII_DEFAULTS, **(cinii or {}))
    return fetch_cinii_sources({"ja": keywords["ja"], "en": keywords["en"]}, appid,
                               num_queries=opts["num_queries"],
                               per_query_count=opts["per_query_count"],
                               max_sources=opts["max_sources"], cache_dir=cache_dir)


def run_s2(ir: Dict[str, Any], items: List[Dict[str, Any]], target_item_ids: List[str],
           client, config: AppConfig, cache_dir: str, n_judgments: int = 3,
           cinii: Optional[Dict[str, int]] = None) -> Dict[str, Any]:
    """S2 を行い，検索・種・解き直し・点検の結果を返す。config は全体の設定。"""
    if not config.cinii_app_id:
        raise SearchResolveError("CiNii の appid（CINII_APP_ID）が設定されていません。")
    card = normalize_objective_card(ir["objective_card"])
    by_id = {it["id"]: it for it in items}
    kw_cfg = config.for_keywords()
    per_item: List[Dict[str, Any]] = []
    all_seeds: List[Dict[str, Any]] = []
    for iid in target_item_ids:
        item = by_id[iid]
        kw = generate_item_keywords(item, client, kw_cfg)
        sources = fetch_for_item(kw, config.cinii_app_id, cache_dir, cinii)
        seeds: List[Dict[str, Any]] = []
        if sources:
            try:
                raw_seeds = _llm_seeds(sources, card, {"ja": kw["ja"], "en": kw["en"]}, client, config)
            except LLMError as exc:
                raise SearchResolveError(f"項目 {iid} のアイデアの種の抽出に失敗しました: {exc}") from exc
            for sd in raw_seeds:
                d = asdict(sd)
                d["item_id"] = iid
                seeds.append(d)
        all_seeds.extend(seeds)
        per_item.append({"item_id": iid, "keywords": kw,
                         "sources": [s.to_dict() for s in sources],
                         "seeds": seeds})
    result: Dict[str, Any] = {"target_item_ids": list(target_item_ids), "items": per_item,
                              "n_sources": sum(len(p["sources"]) for p in per_item),
                              "n_seeds": len(all_seeds), "resolved": False}
    if not all_seeds:
        return result
    solve_cfg = config.for_solve()
    inspect_cfg = config.for_inspect()
    solved = solve_directly(client, solve_cfg, ir, [it["id"] for it in items], seeds=all_seeds)
    inspections: List[Dict[str, Any]] = []
    for cand in solved["candidates"]:
        text = solution_text(cand)
        res = inspect_solution(client, inspect_cfg, items, text, n_judgments, cand["candidate_id"])
        res["solution_text"] = text
        inspections.append(res)
    best = best_candidate(inspections)
    result.update(resolved=True, solve=solved, inspections=inspections,
                  best_candidate_id=best["candidate_id"] if best else None,
                  best_marks=best["marks"] if best else {},
                  best_confidence=best["confidence"] if best else 0.0,
                  route=best["route"] if best else None, finished_at=now())
    return result
