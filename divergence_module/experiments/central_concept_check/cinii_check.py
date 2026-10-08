"""
cinii_check.py
==============
実験3: 検索式（または従来の方式の検索語）を CiNii Research に送り、
件数と上位 3 件のタイトルを記録する。

対象（PLAN.md で事前に決めたとおり）:
    * SP-001 と SP-003
    * 各条件の run1 の出力（runs/<条件>/DP-001_run1.json, DP-002_run1.json）の、
      対象が「文献」の検索式（ja・en）
    * 従来の方式: ../keyword_scope_check/runs/DP-001_run1.json と DP-002_run1.json の
      日本語検索語を 1 語ずつ（パイプラインと同じ送り方）

パラメータはパイプラインと同じ（lang=ja、sortorder=4＝関連度順）、count=3。
応答は cinii_cache/ にキャッシュし、同じ検索式は二度送らない。
通信するときは、前のリクエストから 3.5 秒以上空ける。

実行（divergence_module/ から）:
    python experiments/central_concept_check/cinii_check.py old P0 P2
出力: cinii_results.json（追記・上書き）
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from typing import Any, Dict, List

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))

from config import load_config  # noqa: E402
from source_fetcher import _request_json, _text, _as_list  # noqa: E402

CACHE = os.path.join(HERE, "cinii_cache")
RESULTS = os.path.join(HERE, "cinii_results.json")
TARGETS = {"SP-001": "DP-001_run1.json", "SP-003": "DP-002_run1.json"}
INTERVAL = 3.5
_last_request = [0.0]


def search(q: str, appid: str) -> Dict[str, Any]:
    """1 本の検索式を CiNii に送り、件数と上位 3 件のタイトルを返す（キャッシュあり）。"""
    os.makedirs(CACHE, exist_ok=True)
    key = hashlib.sha1(q.encode("utf-8")).hexdigest()[:16]
    path = os.path.join(CACHE, f"{key}.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    else:
        wait = INTERVAL - (time.time() - _last_request[0])
        if wait > 0:
            time.sleep(wait)
        data = _request_json({"q": q, "count": 3, "start": 1, "lang": "ja", "sortorder": 4}, appid)
        _last_request[0] = time.time()
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"query": q, "response": data}, f, ensure_ascii=False, indent=2)
        data = {"query": q, "response": data}
    resp = data["response"]
    items = _as_list(resp.get("items"))
    return {
        "total": int(resp.get("opensearch:totalResults") or 0),
        "top3": [_text(it.get("title")) for it in items[:3]],
    }


def queries_for(condition: str) -> List[Dict[str, str]]:
    """条件ごとに、送る検索式（SP-001・SP-003）の一覧を返す。"""
    out: List[Dict[str, str]] = []
    for sid, fname in TARGETS.items():
        if condition == "old":
            path = os.path.join(HERE, "..", "keyword_scope_check", "runs", fname)
        else:
            path = os.path.join(HERE, "runs", condition, fname)
        with open(path, encoding="utf-8") as f:
            plan = json.load(f)
        k = next(x for x in plan["subproblem_keywords"] if x["subproblem_id"] == sid)
        if condition == "old":
            for t in k["ja"]:
                out.append({"condition": "old", "subproblem_id": sid, "lang": "ja",
                            "direction": "（従来の方式：1 語ずつ）", "aim": "", "query": t})
        else:
            for q in k["queries"]:
                if q["target"] == "文献":
                    out.append({"condition": condition, "subproblem_id": sid, "lang": q["lang"],
                                "direction": q["direction"], "aim": q["aim"], "query": q["query"]})
    return out


def main() -> None:
    conditions = sys.argv[1:] or ["old"]
    appid = load_config().cinii_app_id
    if not appid:
        sys.exit("[エラー] CINII_APP_ID が未設定です。")

    results: List[Dict[str, Any]] = []
    if os.path.exists(RESULTS):
        with open(RESULTS, encoding="utf-8") as f:
            results = [r for r in json.load(f) if r["condition"] not in conditions]

    for cond in conditions:
        for q in queries_for(cond):
            r = search(q["query"], appid)
            q.update(r)
            results.append(q)
            print(f"[{cond}] {q['subproblem_id']} {q['lang']} total={r['total']:>6}  {q['query'][:70]}")

    with open(RESULTS, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
