"""
judge.py
========
保存した分割結果を，PLAN.md の判定プロンプト（J1〜J4）で判定する（PLAN.md 3 章）。
divergence_module/ から実行する:

    .venv/bin/python experiments/decomposer_v2/judge.py

- 判定のモデルは gpt-4.1，温度 0，response_format=json_object。1 回の呼び出しで 1 項目。
- 各項目を 3 回判定する。回ごとに項目の順番を無作為に並べ替え（シード 20261019 + 回 - 1），
  J2・J3 の A と B も無作為に入れ替える。
- 判定の記録は judgments/<判定>.jsonl に 1 行ずつ追記する（判定・回・順番・入れ替え・ラベル・
  出力の本文・根拠の引用の確認・API が返したモデルの識別子）。すでにある（項目, 回）は飛ばす。
"""

import argparse
import datetime
import json
import os
import random
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import evalcommon as ec  # noqa: E402
from ir_loader import load_and_select  # noqa: E402
from llm_client import LLMError, parse_json  # noqa: E402

MAX_ATTEMPTS = 3  # chat_json と同じ（max_json_retries=2 の再試行を含めて 3 回）
RETRY_NOTE = ("\n\n# 重要\n直前の出力は有効な JSON として解析できませんでした。"
              "前置き・後置き・コードフェンス・説明文を一切付けず、"
              "指定スキーマに厳密一致する JSON オブジェクトのみを出力してください。")


def _now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def call_judge(client, model: str, system: str, user: str, judge: str):
    """判定を 1 回行う。JSON が読めない・ラベルが選択肢にない場合は再試行する（chat_json と同じ追記）。

    戻り値: (解析した出力 or None, 本文, 応答のモデルの識別子, 試行回数, エラー)
    """
    text, resp_model, error = "", None, None
    cur = user
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            resp = client.chat.completions.create(
                model=model, temperature=0, response_format={"type": "json_object"},
                messages=[{"role": "system", "content": system}, {"role": "user", "content": cur}])
            resp_model = getattr(resp, "model", None)
            text = resp.choices[0].message.content or ""
            out = parse_json(text)
            if ec.parse_label(judge, out) != ec.INVALID:
                return out, text, resp_model, attempt, None
            error = "ラベルが選択肢にない"
            last = out
            if attempt == MAX_ATTEMPTS:
                return last, text, resp_model, attempt, error
        except LLMError as exc:
            error = str(exc)
        except Exception as exc:  # noqa: BLE001
            error = repr(exc)
        cur = user + RETRY_NOTE
    return None, text, resp_model, MAX_ATTEMPTS, error


def plan_jobs(items, repeats: int, seed: int = ec.SEED):
    """回ごとの（順番, 項目, 入れ替え）の一覧。判定ごとに両版を混ぜて並べ替える。"""
    jobs = []
    for rep in range(1, repeats + 1):
        rng = random.Random(seed + rep - 1)
        for j in ec.JUDGES:
            order = [it for it in items[j] if ec.judgeable(it)]
            rng.shuffle(order)
            for k, it in enumerate(order):
                swapped = bool(rng.random() < 0.5) if j in ("J2", "J3") else False
                jobs.append({"rep": rep, "order": k, "item": it, "swapped": swapped})
    return jobs


def run(items, prompts, client, model: str, out_dir: str, repeats: int = 3, workers: int = 8,
        seed: int = ec.SEED) -> int:
    os.makedirs(out_dir, exist_ok=True)
    done = ec.load_judgments(out_dir)
    jobs = [jb for jb in plan_jobs(items, repeats, seed)
            if jb["rep"] not in done.get(jb["item"]["item_id"], {})]
    lock = threading.Lock()

    def work(jb):
        it = jb["item"]
        system, user, values = ec.render(it, prompts, jb["swapped"])
        out, text, resp_model, attempts, error = call_judge(client, model, system, user, it["judge"])
        label = ec.parse_label(it["judge"], out)
        rec = {"item_id": it["item_id"], "judge": it["judge"], "rep": jb["rep"], "order": jb["order"],
               "swapped": jb["swapped"], "label": label, "output": out, "raw": text if out is None else None,
               "evidence": ec.check_evidence(it["judge"], out, values),
               "requested_model": model, "response_model": resp_model, "attempts": attempts,
               "error": error, "judged_at": _now()}
        # swapped=True の記録では，出力の a/b は入れ替えた後の向き（ラベルは A・B について対称）
        with lock:
            with open(os.path.join(out_dir, f"{it['judge']}.jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec

    n = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futures = [ex.submit(work, jb) for jb in jobs]
        for fu in as_completed(futures):
            fu.result()
            n += 1
            if n % 100 == 0:
                print(f"  {n}/{len(jobs)}")
    return n


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--runs", default=os.path.join(HERE, "runs"))
    p.add_argument("--out", default=os.path.join(HERE, "judgments"))
    p.add_argument("--ir", default=os.path.join(ec.ROOT, "data", "IR_1215.jsonl"))
    p.add_argument("--model", default="gpt-4.1")
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--workers", type=int, default=8)
    args = p.parse_args()

    from config import load_config
    from llm_client import build_client

    os.chdir(ec.ROOT)
    card = load_and_select(args.ir).objective_card
    runs, failed = ec.load_runs(args.runs)
    items = ec.build_items(runs, card)
    prompts = ec.load_prompts()
    total = {j: sum(1 for it in items[j] if ec.judgeable(it)) for j in ec.JUDGES}
    print(f"[info] 成功した試行 {len(runs)}，失敗した試行 {len(failed)}。判定の項目: {total}（各 {args.repeats} 回）")
    client = build_client(load_config())
    n = run(items, prompts, client, args.model, args.out, args.repeats, args.workers)
    print(f"[完了] {n} 件の判定を記録しました: {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
