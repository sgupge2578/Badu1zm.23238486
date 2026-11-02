"""
pilot_judge.py
==============
予備判定（PLAN.md 変更3）。基準の案（pilot/prompts.md）で，E1・E2・E6・E7・E8・E9・E10・E13 を判定する。
divergence_module/ から実行する:

    .venv/bin/python experiments/decomposition_8req/pilot/pilot_judge.py            # 判定
    .venv/bin/python experiments/decomposition_8req/pilot/pilot_judge.py --dry-run  # 件数とプロンプトの例だけ

- 判定のモデルは gpt-4.1，温度 0，response_format=json_object。1 回の呼び出しで 1 項目。
- 各項目を 3 回判定する。回ごとに項目の順番を無作為に並べ替え（シード 20261103 + 回 - 1），
  E8・E9 の A と B も無作為に入れ替える。
- 判定の記録は pilot/judgments/<判定>.jsonl に 1 行ずつ追記する。すでにある（項目, 回）は飛ばす。
"""

import argparse
import datetime
import json
import os
import random
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

PILOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(PILOT))

import common_view as cv  # noqa: E402
from ir_loader import load_and_select  # noqa: E402
from llm_client import LLMError, parse_json  # noqa: E402

MAX_ATTEMPTS = 3
RETRY_NOTE = ("\n\n# 重要\n直前の出力は有効な JSON として解析できませんでした。"
              "前置き・後置き・コードフェンス・説明文を一切付けず、"
              "指定スキーマに厳密一致する JSON オブジェクトのみを出力してください。")


def _now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def call_judge(client, model: str, system: str, user: str, judge: str):
    """判定を 1 回行う。JSON が読めない・ラベルが選択肢にない場合は再試行する（前回の judge.py と同じ）。"""
    text, resp_model, error, last = "", None, None, None
    cur = user
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            resp = client.chat.completions.create(
                model=model, temperature=0, response_format={"type": "json_object"},
                messages=[{"role": "system", "content": system}, {"role": "user", "content": cur}])
            resp_model = getattr(resp, "model", None)
            text = resp.choices[0].message.content or ""
            out = parse_json(text)
            if cv.parse_label(judge, out) != cv.INVALID:
                return out, text, resp_model, attempt, None
            error, last = "ラベルが選択肢にない", out
            if attempt == MAX_ATTEMPTS:
                return last, text, resp_model, attempt, error
        except LLMError as exc:
            error = str(exc)
        except Exception as exc:  # noqa: BLE001
            error = repr(exc)
        cur = user + RETRY_NOTE
    return None, text, resp_model, MAX_ATTEMPTS, error


def plan_jobs(items, repeats: int, seed: int = cv.PILOT_SEED):
    jobs = []
    for rep in range(1, repeats + 1):
        rng = random.Random(seed + rep - 1)
        for j in cv.JUDGES:
            order = [it for it in items[j] if cv.judgeable(it)]
            rng.shuffle(order)
            for k, it in enumerate(order):
                swapped = bool(rng.random() < 0.5) if j in cv.SWAP_JUDGES else False
                jobs.append({"rep": rep, "order": k, "item": it, "swapped": swapped})
    return jobs


def run(items, prompts, client, model: str, out_dir: str, repeats: int, workers: int) -> int:
    os.makedirs(out_dir, exist_ok=True)
    done = cv.load_judgments(out_dir)
    jobs = [jb for jb in plan_jobs(items, repeats)
            if jb["rep"] not in done.get(jb["item"]["item_id"], {})]
    lock = threading.Lock()

    def work(jb):
        it = jb["item"]
        system, user, values = cv.render(it, prompts, jb["swapped"])
        out, text, resp_model, attempts, error = call_judge(client, model, system, user, it["judge"])
        rec = {"item_id": it["item_id"], "judge": it["judge"], "rep": jb["rep"], "order": jb["order"],
               "swapped": jb["swapped"], "label": cv.parse_label(it["judge"], out), "output": out,
               "raw": text if out is None else None, "evidence": cv.check_evidence(it["judge"], out, values),
               "requested_model": model, "response_model": resp_model, "attempts": attempts,
               "error": error, "judged_at": _now()}
        # swapped=True の記録では，出力の a/b は入れ替えた後の向き
        with lock:
            with open(os.path.join(out_dir, f"{it['judge']}.jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    n = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for fu in as_completed([ex.submit(work, jb) for jb in jobs]):
            fu.result()
            n += 1
            if n % 200 == 0:
                print(f"  {n}/{len(jobs)}", flush=True)
    return n


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--runs", default=cv.RUNS_DIR)
    p.add_argument("--out", default=os.path.join(PILOT, "judgments"))
    p.add_argument("--ir", default=os.path.join(cv.ROOT, "data", "IR_1215.jsonl"))
    p.add_argument("--model", default="gpt-4.1")
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()

    os.chdir(cv.ROOT)
    card = load_and_select(args.ir).objective_card
    runs, failed = cv.load_runs(args.runs)
    items = cv.build_items(runs, card)
    prompts = cv.load_prompts()
    total = {j: sum(1 for it in items[j] if cv.judgeable(it)) for j in cv.JUDGES}
    excluded = {j: sum(1 for it in items[j] if not cv.judgeable(it)) for j in cv.JUDGES}
    print(f"[info] 成功した試行 {len(runs)}，失敗した試行 {len(failed)}")
    print(f"[info] 判定の項目: {total}（各 {args.repeats} 回）。判定できない項目: {excluded}")
    if args.dry_run:
        for j in cv.JUDGES:
            it = next(x for x in items[j] if cv.judgeable(x))
            system, user, _ = cv.render(it, prompts)
            print(f"\n===== {j} {it['item_id']} =====\n{user}")
        return 0

    from config import load_config
    from llm_client import build_client
    client = build_client(load_config())
    n = run(items, prompts, client, args.model, args.out, args.repeats, args.workers)
    print(f"[完了] {n} 件の判定を記録しました: {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
