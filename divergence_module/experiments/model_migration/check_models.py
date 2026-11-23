"""
check_models.py
===============
OpenAI のモデル廃止（gpt-4o-mini・gpt-4.1 は 2027-01-14 に終了）に合わせて、
代替モデルの候補が本システムの呼び出し方で使えるかを 1 回ずつ確かめる。

確かめること:
    1. temperature 0.7 / 0 / 送らない、のそれぞれで呼べるか
    2. JSON モード（response_format=json_object）で JSON が返るか
    3. 日付付きのスナップショットがモデル一覧にあるか
    4. 所要時間と、応答に入る実際のモデルの識別子

使い方（divergence_module/ から。API キーは .env から config.py が読む）:
    .venv/bin/python experiments/model_migration/check_models.py
結果は experiments/model_migration/check_result.json に保存する。
"""

import json
import os
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))

from config import load_config  # noqa: E402

CANDIDATES = ["gpt-6-luna", "gpt-5.5", "gpt-6.1-sol"]
SYSTEM = "あなたは指示に従って JSON だけを出力するアシスタントです。"
USER = ('次の語の上位概念を日本語で 3 つ挙げ、{"terms": ["...", "...", "..."]} の形の '
        'JSON だけを出力してください。語: 共働き家庭の夕食づくり')


def _call(client, model, temperature, force_json):
    """1 回呼び、結果（成否・所要時間・応答のモデル・本文の先頭）を dict で返す。"""
    kwargs = {"model": model,
              "messages": [{"role": "system", "content": SYSTEM},
                           {"role": "user", "content": USER}]}
    if temperature is not None:
        kwargs["temperature"] = temperature
    if force_json:
        kwargs["response_format"] = {"type": "json_object"}
    start = time.time()
    try:
        resp = client.chat.completions.create(**kwargs)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "seconds": round(time.time() - start, 1), "error": str(exc)[:300]}
    content = resp.choices[0].message.content or ""
    try:
        json.loads(content)
        is_json = True
    except ValueError:
        is_json = False
    return {"ok": True, "seconds": round(time.time() - start, 1),
            "response_model": resp.model, "finish_reason": resp.choices[0].finish_reason,
            "is_json": is_json, "content_head": content[:200]}


def main():
    config = load_config()
    if not config.use_llm:
        sys.exit("API キーが設定されていません。")
    from openai import OpenAI
    kwargs = {"api_key": config.api_key}
    if config.base_url:
        kwargs["base_url"] = config.base_url
    client = OpenAI(**kwargs)

    listed = sorted(m.id for m in client.models.list())
    result = {"checked_at": datetime.now().isoformat(timespec="seconds"), "models": {}}
    for model in CANDIDATES:
        # 日付付きのスナップショット（例: gpt-5.5-2026-xx-xx）を一覧から探す
        snapshots = [m for m in listed if m.startswith(model + "-") and m[len(model) + 1:][:1].isdigit()]
        entry = {"listed": model in listed, "snapshots": snapshots, "calls": {}}
        for label, temperature in (("temp_0.7", 0.7), ("temp_0", 0.0), ("temp_default", None)):
            entry["calls"][label + "_json"] = _call(client, model, temperature, True)
            print(model, label, entry["calls"][label + "_json"].get("ok"), flush=True)
        result["models"][model] = entry
    # 廃止予定の現行モデルも、比較のため一覧にあるかだけ記録する
    result["current_models_listed"] = {m: (m in listed) for m in ("gpt-4o-mini", "gpt-4.1")}

    out = os.path.join(os.path.dirname(__file__), "check_result.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print("保存:", out)


if __name__ == "__main__":
    main()
