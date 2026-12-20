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

2026-12-07 の改訂案（元の IR を直接解く形。docs/research_context.md の「流れの改訂案」）では
run_s2_raw を使う。違いは次のとおり。
    * 項目は objective・contradiction を句点で区切った文（solution_inspector.sentence_items）。
    * 検索語の観点ごとに少なくとも 1 語ずつ検索する（観点をまたいで交互に並べた語の先頭から，
      観点の数と 4 の大きい方の語数を検索し，1 語につき 3 件まで取る。上位 4 語だけだと，
      観点が多いときに検索されない観点が出るため）。
    * 解き直しは，元の IR と種だけを渡す（項目の一覧も S1 の解決策も渡さない。direct_solver.solve_raw）。
    * S1 と S2 の候補を合わせた中から最もよい候補を選ぶ（印が同じなら，文献を使った S2 の候補）。
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any, Dict, List, Optional

from config import AppConfig
from direct_solver import solution_text, solve_directly, solve_raw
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


# --------------------------------------------------------------------------- #
# 元の IR を直接解く形の S2（2026-12-07 の改訂案）
# --------------------------------------------------------------------------- #
RAW_PER_QUERY = 3      # 1 語につき取る件数
RAW_MIN_QUERIES = 4    # 検索する語の数の下限（観点がこれより少ないとき）


def raw_cinii_options(keywords: Dict[str, Any]) -> Dict[str, int]:
    """観点ごとに少なくとも 1 語ずつ検索する件数の設定。

    keywords["ja"] は観点をまたいで交互に並べた語（item_keyword_generator）なので，先頭から観点の数だけ
    取れば，各観点の 1 語目がそろう。
    """
    n = max(RAW_MIN_QUERIES, len(keywords.get("facets") or []))
    return {"num_queries": n, "per_query_count": RAW_PER_QUERY, "max_sources": n * RAW_PER_QUERY}


def run_s2_raw(ir: Dict[str, Any], items: List[Dict[str, Any]], target_item_ids: List[str],
               s1_inspections: List[Dict[str, Any]], client, config: AppConfig, cache_dir: str,
               n_judgments: int = 3, criteria_version: str = "v3") -> Dict[str, Any]:
    """改訂案の S2。ir は元の IR（加工しない），items は sentence_items の項目（X1 を含む）。

    s1_inspections は S1 の候補の点検結果（solution_text を含む）。S1 と S2 の候補を合わせて最もよい
    候補を選ぶ。config は全体の設定。
    """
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
        opts = raw_cinii_options(kw)
        sources = fetch_for_item(kw, config.cinii_app_id, cache_dir, opts)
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
        per_item.append({"item_id": iid, "keywords": kw, "cinii_options": opts,
                         "sources": [s.to_dict() for s in sources], "seeds": seeds})
    result: Dict[str, Any] = {"mode": "raw", "target_item_ids": list(target_item_ids), "items": per_item,
                              "n_sources": sum(len(p["sources"]) for p in per_item),
                              "n_seeds": len(all_seeds), "resolved": False}
    if not all_seeds:
        return result
    solved = solve_raw(client, config.for_solve(), ir, seeds=all_seeds, prefix="R")
    inspect_cfg = config.for_inspect()
    inspections: List[Dict[str, Any]] = []
    for cand in solved["candidates"]:
        text = solution_text(cand)
        res = inspect_solution(client, inspect_cfg, items, text, n_judgments, cand["candidate_id"],
                               criteria_version)
        res["solution_text"] = text
        inspections.append(res)
    # 印が同じなら S2 の候補を選ぶため，S2 の候補を先に並べる（best_candidate は同じなら先の候補）
    pool = inspections + list(s1_inspections)
    best = best_candidate(pool)
    result.update(resolved=True, solve=solved, inspections=inspections,
                  pool_candidate_ids=[r["candidate_id"] for r in pool],
                  best_candidate_id=best["candidate_id"] if best else None,
                  best_from=("S2" if best is not None and any(best is r for r in inspections) else "S1"),
                  best_marks=best["marks"] if best else {},
                  best_confidence=best["confidence"] if best else 0.0,
                  route=best["route"] if best else None, finished_at=now())
    return result
