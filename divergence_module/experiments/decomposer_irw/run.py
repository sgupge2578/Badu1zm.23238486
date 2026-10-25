"""
run.py
======
問題分割第2版の IRW（案B）を，IR_1215 で 5 回順に実行する（PLAN.md の「手順」）。
divergence_module/ から実行する:

    .venv/bin/python experiments/decomposer_irw/run.py                          # runs/ に書く
    .venv/bin/python experiments/decomposer_irw/run.py contradiction_sentences  # contradiction_sentences/runs/ に書く

各回は main.py を同じプロセスで呼び出す（--condition C --stop-after decomposition --decomposition-prompt v2）。
LLM クライアントは experiments/decomposer_v2/run.py の RecordingClient で包み，送ったプロンプトと応答を
runs/run<N>/calls.json に，標準出力と標準エラーを log.txt に残す。
元の IR ファイルのハッシュを実行の前後で記録する。
失敗した回も残し，やり直しで置き換えない。すでに ir_decomposed.json か failed.json がある回は飛ばす。
"""

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))  # divergence_module/
sys.path.insert(0, os.path.join(ROOT, "src"))

# 第2版の実験の記録用クライアントを使う（同じ名前の run.py なので，別名で読み込む）
_spec = importlib.util.spec_from_file_location(
    "decomposer_v2_run", os.path.join(ROOT, "experiments", "decomposer_v2", "run.py"))
v2run = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(v2run)

RUNS = os.path.join(HERE, "runs")
N_TRIALS = 5
IR_PATH = os.path.join("data", "IR_1215.jsonl")
ARGS = ["--condition", "C", "--stop-after", "decomposition", "--decomposition-prompt", "v2"]
ENV = {"DECOMPOSITION_MODEL": "gpt-5.5", "DECOMPOSITION_TEMPERATURE": "default",
       "IR_COPY_MAX_RETRIES": "2", "LLM_MAX_JSON_RETRIES": "2"}


def _sha256(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def run_trial(n: int) -> dict:
    import llm_client
    import main as main_mod

    out = os.path.join(RUNS, f"run{n}")
    if os.path.exists(os.path.join(out, "ir_decomposed.json")) or \
            os.path.exists(os.path.join(out, "failed.json")):
        print(f"skip {out}")
        return {}
    os.makedirs(out, exist_ok=True)

    recorders = []

    def build_recording_client(config):
        rc = v2run.RecordingClient(llm_client.build_client(config))
        recorders.append(rc)
        return rc

    main_mod.build_client = build_recording_client
    argv = ARGS + ["--out-dir", out]
    hash_before = _sha256(IR_PATH)
    started = v2run._now()
    buf = io.StringIO()
    code = None
    error = None
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        try:
            code = main_mod.main(argv)
        except Exception:  # noqa: BLE001
            error = traceback.format_exc()
            print(error)
    finished = v2run._now()
    hash_after = _sha256(IR_PATH)
    with open(os.path.join(out, "log.txt"), "w", encoding="utf-8") as f:
        f.write(buf.getvalue())
    calls = [c for rc in recorders for c in rc.calls]
    with open(os.path.join(out, "calls.json"), "w", encoding="utf-8") as f:
        json.dump({"argv": argv, "env": ENV, "started_at": started, "finished_at": finished,
                   "exit_code": code, "calls": calls}, f, ensure_ascii=False, indent=2)
    ok = code == 0 and error is None and os.path.exists(os.path.join(out, "ir_decomposed.json"))
    trial = {"run": n, "ok": ok, "exit_code": code, "started_at": started, "finished_at": finished,
             "n_api_calls": len(calls),
             "response_models": sorted({str(c.get("response_model")) for c in calls if c.get("ok")}),
             "ir_sha256_before": hash_before, "ir_sha256_after": hash_after,
             "ir_unchanged": hash_before == hash_after}
    if not ok:
        with open(os.path.join(out, "failed.json"), "w", encoding="utf-8") as f:
            json.dump(dict(trial, log_tail=buf.getvalue()[-2000:]), f, ensure_ascii=False, indent=2)
    print(f"run{n}: {'ok' if ok else 'FAILED'} ({len(calls)} API calls, {trial['response_models']})")
    return trial


def main() -> int:
    global RUNS
    # 引数があれば，HERE の下のそのディレクトリの runs/ に書く（条件ごとに分けるため）
    if len(sys.argv) > 1:
        RUNS = os.path.join(HERE, sys.argv[1], "runs")
    os.chdir(ROOT)
    os.environ.update(ENV)
    trials_path = os.path.join(RUNS, "trials.json")
    trials = []
    if os.path.exists(trials_path):
        with open(trials_path, encoding="utf-8") as f:
            trials = json.load(f)
    for n in range(1, N_TRIALS + 1):
        t = run_trial(n)
        if t:
            trials.append(t)
            os.makedirs(RUNS, exist_ok=True)
            with open(trials_path, "w", encoding="utf-8") as f:
                json.dump(trials, f, ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
