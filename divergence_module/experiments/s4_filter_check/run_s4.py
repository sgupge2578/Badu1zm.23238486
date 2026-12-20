"""
run_s4.py
=========
S4 の最初の段階（分割 → フィルター → 作り直し・追加。2026-12-21）を，2026-12-07 の改訂案の実行で
問題分割へ進んだ回（experiments/raw_solve_check/runs/run1〜run4）の ir_s3.json から実行する。
divergence_module/ から実行する（回ごとに別のプロセスで動かせる）:

    .venv/bin/python experiments/s4_filter_check/run_s4.py run1

1. ir_s3.json の目標の要素を J1（要件①）で判定する（12-07 の S3 には J1 がなかったため，ここで判定する）。
   条件・様子だけの要素があれば，流れでは取り出しからやり直すところなので，ここで止めて記録する。
2. run_s4_filter で分割（呼び出し 2 から）とフィルターを行う。
各回の出力は runs/<回>/ に書く。LLM クライアントは RecordingClient で包み，calls.json に残す。
元の ir_s3.json のハッシュを実行の前後で記録する。すでに s4_filter.md か failed.json がある回は飛ばす。
"""

import hashlib
import importlib.util
import json
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))  # divergence_module/
sys.path.insert(0, os.path.join(ROOT, "src"))

# 分割・作り直しは gpt-5.5（DECOMPOSITION_MODEL）。フィルターの判定は gpt-6-luna（FILTER_MODEL）
ENV = {"OPENAI_MODEL": "gpt-6-luna", "LLM_TEMPERATURE": "default",
       "DECOMPOSITION_MODEL": "gpt-5.5", "DECOMPOSITION_TEMPERATURE": "default",
       "FILTER_MODEL": "gpt-6-luna", "FILTER_TEMPERATURE": "default",
       "IR_COPY_MAX_RETRIES": "2", "LLM_MAX_JSON_RETRIES": "2"}
os.environ.update(ENV)

_spec = importlib.util.spec_from_file_location(
    "decomposer_v2_run", os.path.join(ROOT, "experiments", "decomposer_v2", "run.py"))
v2run = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(v2run)

from config import load_config  # noqa: E402
from decomposition_filter import judge_goal_elements  # noqa: E402
from direct_solve_flow import run_s4_filter  # noqa: E402
import llm_client  # noqa: E402

RUNS = os.path.join(HERE, "runs")
SRC_RUNS = os.path.join(ROOT, "experiments", "raw_solve_check", "runs")


def _sha256(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def main(name: str) -> None:
    out = os.path.join(RUNS, name)
    if os.path.exists(os.path.join(out, "s4_filter.md")) or os.path.exists(os.path.join(out, "failed.json")):
        print(f"skip {out}")
        return
    os.makedirs(out, exist_ok=True)
    src = os.path.join(SRC_RUNS, name, "ir_s3.json")
    with open(src, encoding="utf-8") as f:
        ir_s3 = json.load(f)
    config = load_config()
    client = v2run.RecordingClient(llm_client.build_client(config))
    trial = {"run": name, "source": os.path.relpath(src, ROOT), "ir_s3_sha256_before": _sha256(src),
             "started_at": v2run._now()}
    error = None
    try:
        goal = judge_goal_elements(ir_s3, client, config)
        with open(os.path.join(out, "goal_check.json"), "w", encoding="utf-8") as f:
            json.dump(goal, f, ensure_ascii=False, indent=2)
        trial["condition_only_ids"] = goal["condition_only_ids"]
        trial["j1_labels"] = {e["element_id"]: e["labels"] for e in goal["elements"]}
        if goal["condition_only_ids"]:
            trial["stopped"] = "条件・様子だけの目標の要素がある（流れでは取り出しからやり直す）"
        else:
            res = run_s4_filter(ir_s3, client, config, out)
            trial.update(res)
    except Exception:  # noqa: BLE001
        error = traceback.format_exc()
        print(error)
    trial["finished_at"] = v2run._now()
    trial["ir_s3_sha256_after"] = _sha256(src)
    trial["n_api_calls"] = len(client.calls)
    trial["response_models"] = sorted({str(c.get("response_model")) for c in client.calls if c.get("ok")})
    with open(os.path.join(out, "calls.json"), "w", encoding="utf-8") as f:
        json.dump({"env": ENV, "calls": client.calls}, f, ensure_ascii=False, indent=2)
    if error is not None:
        trial["error"] = error
        with open(os.path.join(out, "failed.json"), "w", encoding="utf-8") as f:
            json.dump(trial, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out, "trial.json"), "w", encoding="utf-8") as f:
        json.dump(trial, f, ensure_ascii=False, indent=2)
    print(f"{name}: {'ok' if error is None else 'failed'} route={trial.get('route')} "
          f"usable={trial.get('usable_pattern_ids')} calls={trial['n_api_calls']}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
