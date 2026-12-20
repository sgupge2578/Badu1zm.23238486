"""
run_plan_b.py
=============
案 B（2026-12-13 の打ち合わせで既定に決まった。S1 で完了しても，X1 を除くすべての項目を 1 回ずつ検索して
解き直す）を，IR_1215 の 2026-12-07 の 5 回の実行のうち S1 で完了した run5 の S1 の結果から動かす。
src/direct_solve_flow.py の run_raw_flow が案 B のときに行う処理（search_resolve.run_s2_raw）と同じものを，
保存した S1 の結果（runs/run5/s1.json）に続けて行う。S1 をやり直さないのは，IR_1215 では S1 で完了する
回が少なく（5 回中 1 回），完了した回の結果で案 B の部分だけを確かめるため。divergence_module/ から実行する:

    .venv/bin/python experiments/raw_solve_check/run_plan_b.py

出力は runs/run5_planB/（s2.json・summary.json・calls.json）。すでに summary.json か failed.json があれば
何もしない（やり直しで置き換えない）。
注意: run5 の S1 の点検は 2026-12-07 の判定の基準（例文を替える前の v3）によるもの。解き直した候補の
点検は，2026-12-21 に例文を替えた後の v3 で行う。
"""

import importlib.util
import json
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))  # divergence_module/
sys.path.insert(0, os.path.join(ROOT, "src"))

# run_flow.py と同じモデル（検索語は gpt-5.5，解き直し・点検・アイデアの種は gpt-6-luna）
ENV = {"OPENAI_MODEL": "gpt-6-luna", "LLM_TEMPERATURE": "default",
       "KEYWORD_MODEL": "gpt-5.5", "KEYWORD_TEMPERATURE": "default",
       "SOLVE_MODEL": "gpt-6-luna", "SOLVE_TEMPERATURE": "default",
       "INSPECT_MODEL": "gpt-6-luna", "INSPECT_TEMPERATURE": "default",
       "LLM_MAX_JSON_RETRIES": "2"}
os.environ.update(ENV)

_spec = importlib.util.spec_from_file_location(
    "decomposer_v2_run", os.path.join(ROOT, "experiments", "decomposer_v2", "run.py"))
v2run = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(v2run)

from config import load_config  # noqa: E402
from ir_loader import load_and_select  # noqa: E402
import llm_client  # noqa: E402
from search_resolve import run_s2_raw  # noqa: E402
from solution_inspector import KIND_FEASIBILITY  # noqa: E402

S1_PATH = os.path.join(HERE, "runs", "run5", "s1.json")
OUT = os.path.join(HERE, "runs", "run5_planB")
IR_PATH = os.path.join(ROOT, "data", "IR_1215.jsonl")
CACHE_DIR = os.path.join(ROOT, "data", "cache")


def main() -> None:
    if os.path.exists(os.path.join(OUT, "summary.json")) or os.path.exists(os.path.join(OUT, "failed.json")):
        print(f"skip {OUT}")
        return
    os.makedirs(OUT, exist_ok=True)
    with open(S1_PATH, encoding="utf-8") as f:
        s1 = json.load(f)
    if s1["route"] != "done":
        raise SystemExit(f"run5 の S1 が完了になっていません: {s1['route']}")
    config = load_config()
    client = v2run.RecordingClient(llm_client.build_client(config))
    record = load_and_select(IR_PATH)
    targets = [it["id"] for it in s1["items"] if it["kind"] != KIND_FEASIBILITY]
    started = v2run._now()
    summary = {"env": ENV, "s1_from": "runs/run5/s1.json", "s1_best_candidate_id": s1["best_candidate_id"],
               "s1_best_marks": s1["best_marks"], "targets": targets, "started_at": started}
    try:
        s2 = run_s2_raw(record.raw, s1["items"], targets, s1["inspections"], client, config,
                        CACHE_DIR, 3, s1["criteria_version"])
        with open(os.path.join(OUT, "s2.json"), "w", encoding="utf-8") as f:
            json.dump(s2, f, ensure_ascii=False, indent=2)
        summary.update(ok=True, n_sources=s2["n_sources"], n_seeds=s2["n_seeds"], resolved=s2["resolved"],
                       resolve_candidates={r["candidate_id"]: r["marks"] for r in s2.get("inspections", [])},
                       best_candidate_id=s2.get("best_candidate_id"), best_from=s2.get("best_from"),
                       best_marks=s2.get("best_marks"), route=s2.get("route"))
    except Exception:  # noqa: BLE001
        summary.update(ok=False, error=traceback.format_exc())
        print(summary["error"])
    summary.update(finished_at=v2run._now(), n_api_calls=len(client.calls),
                   response_models=sorted({str(c.get("response_model")) for c in client.calls if c.get("ok")}))
    with open(os.path.join(OUT, "calls.json"), "w", encoding="utf-8") as f:
        json.dump({"env": ENV, "calls": client.calls}, f, ensure_ascii=False, indent=2)
    name = "summary.json" if summary["ok"] else "failed.json"
    with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(json.dumps({k: v for k, v in summary.items() if k not in ("env", "error")}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
