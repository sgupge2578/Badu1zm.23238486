"""
run_inspection_check.py
=======================
改訂案（2026-12-07）の点検の項目 O1・X1 の判定を，下書きした解決策の案（inspection_cases.json）で確かめる。
各案を，対応する 1 つの項目について 3 回ずつ判定する（src/solution_inspector.py の judge_once）。
divergence_module/ から実行する:

    .venv/bin/python experiments/raw_solve_check/run_inspection_check.py [v3 [保存先の名前]]

1 つ目の引数は判定の基準の版（src/solution_inspector.py の CRITERIA。省略時は v3）。
結果は inspection_runs/<保存先の名前>/judgments.json に書く（保存先の名前の省略時は版の名前）。
2026-12-21 に例文を替えた後の確認は，保存先の名前を v3_wording1221 として実行した。途中で止まっても，判定済みの分は残し，
もう一度実行すると残りだけを判定する（やり直しで置き換えない）。
"""

import json
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))  # divergence_module/
sys.path.insert(0, os.path.join(ROOT, "src"))

# 点検のモデルを明示する（.env の OPENAI_MODEL に左右されないように）
ENV = {"INSPECT_MODEL": "gpt-6-luna", "INSPECT_TEMPERATURE": "default", "LLM_MAX_JSON_RETRIES": "2"}
os.environ.update(ENV)

from config import load_config  # noqa: E402
from ir_passthrough import now  # noqa: E402
from llm_client import build_client, response_models  # noqa: E402
import solution_inspector as si  # noqa: E402

N_JUDGMENTS = 3
WORKERS = 4
VERSION = sys.argv[1] if len(sys.argv) > 1 else "v3"
if VERSION not in si.CRITERIA:
    raise SystemExit(f"判定の基準の版は {', '.join(si.CRITERIA)} のどれかです: {VERSION}")
RUN_NAME = sys.argv[2] if len(sys.argv) > 2 else VERSION
OUT_DIR = os.path.join(HERE, "inspection_runs", RUN_NAME)
OUT = os.path.join(OUT_DIR, "judgments.json")


def main() -> None:
    with open(os.path.join(HERE, "inspection_cases.json"), encoding="utf-8") as f:
        spec = json.load(f)
    items = {it["id"]: it for it in spec["items"]}
    os.makedirs(OUT_DIR, exist_ok=True)
    done = {}
    if os.path.exists(OUT):
        with open(OUT, encoding="utf-8") as f:
            done = {(j["case_id"], j["n"]): j for j in json.load(f)["judgments"]}
    config = load_config().for_inspect()
    client = build_client(config)
    if client is None:
        raise SystemExit("OPENAI_API_KEY が設定されていません。")
    todo = [(c, n) for c in spec["cases"] for n in range(1, N_JUDGMENTS + 1)
            if (c["case_id"], n) not in done]
    print(f"判定 {len(todo)} 回（済み {len(done)} 回）model={config.model} 基準={VERSION}")
    lock = threading.Lock()
    started = now()

    def save() -> None:
        rows = sorted(done.values(), key=lambda j: (j["case_id"], j["n"]))
        with open(OUT, "w", encoding="utf-8") as f:
            json.dump({"env": ENV, "criteria_version": VERSION, "model": config.model, "n_judgments": N_JUDGMENTS,
                       "started_at": started, "finished_at": now(),
                       "response_models": response_models(), "judgments": rows},
                      f, ensure_ascii=False, indent=2)

    def work(job):
        case, n = job
        item = items[case["item_id"]]
        prompt = si.build_inspection_prompt(item, case["solution_text"], VERSION)
        rec = {"case_id": case["case_id"], "item_id": case["item_id"], "n": n,
               "started_at": now(), "user_prompt": prompt["user"]}
        try:
            rec.update(si.judge_once(client, config, item, case["solution_text"], VERSION))
            rec["ok"] = True
        except Exception as exc:  # noqa: BLE001
            rec.update(ok=False, error=repr(exc))
        rec["finished_at"] = now()
        with lock:
            if rec["ok"]:
                done[(case["case_id"], n)] = rec
                save()
            print(f"{case['case_id']} #{n}: {rec.get('mark', 'ERROR ' + rec.get('error', ''))}", flush=True)

    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        list(ex.map(work, todo))
    save()
    print(f"判定済み {len(done)} / {len(spec['cases']) * N_JUDGMENTS}")


if __name__ == "__main__":
    main()
