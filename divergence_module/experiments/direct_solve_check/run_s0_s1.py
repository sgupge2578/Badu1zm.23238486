"""
run_s0_s1.py
============
実験 2: 試行中の流れの S0（目標の要素の取り出し）と S1（直接解く・点検）を，IR_1215 で 5 回順に実行する
（src/direct_solve_flow.py の run_s0_s1）。divergence_module/ から実行する:

    .venv/bin/python experiments/direct_solve_check/run_s0_s1.py

各回の出力は runs/run<N>/ に書く（ir_s0.json・ir_copy_check.json・direct_solve.json・direct_solve.md）。
LLM クライアントは experiments/decomposer_v2/run.py の RecordingClient で包み，送ったプロンプトと応答を
calls.json に残す。元の IR ファイルのハッシュを実行の前後で記録する。
失敗した回も残し，やり直しで置き換えない。すでに direct_solve.json か failed.json がある回は飛ばす。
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

# S0 は問題分割の呼び出し 1 なので，問題分割と同じ gpt-5.5。直接解く段階と点検は gpt-6-luna
ENV = {"DECOMPOSITION_MODEL": "gpt-5.5", "DECOMPOSITION_TEMPERATURE": "default",
       "SOLVE_MODEL": "gpt-6-luna", "SOLVE_TEMPERATURE": "default",
       "INSPECT_MODEL": "gpt-6-luna", "INSPECT_TEMPERATURE": "default",
       "IR_COPY_MAX_RETRIES": "2", "LLM_MAX_JSON_RETRIES": "2"}
os.environ.update(ENV)

_spec = importlib.util.spec_from_file_location(
    "decomposer_v2_run", os.path.join(ROOT, "experiments", "decomposer_v2", "run.py"))
v2run = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(v2run)

from config import load_config  # noqa: E402
from direct_solve_flow import run_s0_s1  # noqa: E402
from ir_loader import load_and_select  # noqa: E402
import llm_client  # noqa: E402

RUNS = os.path.join(HERE, "runs")
N_TRIALS = 5
IR_PATH = os.path.join(ROOT, "data", "IR_1215.jsonl")


def _sha256(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def run_trial(n: int) -> dict:
    out = os.path.join(RUNS, f"run{n}")
    if os.path.exists(os.path.join(out, "direct_solve.json")) or \
            os.path.exists(os.path.join(out, "failed.json")):
        print(f"skip {out}")
        return {}
    os.makedirs(out, exist_ok=True)
    config = load_config()
    client = v2run.RecordingClient(llm_client.build_client(config))
    hash_before = _sha256(IR_PATH)
    record = load_and_select(IR_PATH)
    started = v2run._now()
    error = None
    result = None
    try:
        result = run_s0_s1(record.raw, client, config, out)
    except Exception:  # noqa: BLE001
        error = traceback.format_exc()
        print(error)
    finished = v2run._now()
    with open(os.path.join(out, "calls.json"), "w", encoding="utf-8") as f:
        json.dump({"env": ENV, "started_at": started, "finished_at": finished, "calls": client.calls},
                  f, ensure_ascii=False, indent=2)
    trial = {"run": n, "ok": error is None, "started_at": started, "finished_at": finished,
             "n_api_calls": len(client.calls),
             "response_models": sorted({str(c.get("response_model")) for c in client.calls if c.get("ok")}),
             "ir_sha256_before": hash_before, "ir_sha256_after": _sha256(IR_PATH)}
    if result is not None:
        trial.update(best_candidate_id=result["best_candidate_id"], route=result["route"],
                     best_marks=result["best_marks"], best_confidence=result["best_confidence"])
    if error is not None:
        trial["error"] = error
        with open(os.path.join(out, "failed.json"), "w", encoding="utf-8") as f:
            json.dump(trial, f, ensure_ascii=False, indent=2)
    print(f"run{n}: {'ok' if error is None else 'failed'} route={trial.get('route')} "
          f"marks={trial.get('best_marks')} calls={trial['n_api_calls']}", flush=True)
    return trial


def main() -> None:
    os.makedirs(RUNS, exist_ok=True)
    path = os.path.join(RUNS, "trials.json")
    trials = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            trials = json.load(f)
    for n in range(1, N_TRIALS + 1):
        t = run_trial(n)
        if t:
            trials.append(t)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(trials, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
