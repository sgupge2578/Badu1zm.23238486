"""
run.py
======
問題分割プロンプト第1版（subir）と第2版（v2，全フラグ有効）を，交互に 5 回ずつ実行する（PLAN.md の「実行」）。
divergence_module/ から実行する:

    .venv/bin/python experiments/decomposer_v2/run.py

各試行は main.py を同じプロセスで呼び出す（--condition C --stop-after decomposition）。
LLM クライアントを包んで，API に送ったモデル名・API が返したモデルの識別子・呼び出しの時刻・成否を
runs/<版>/run<N>/calls.json に（送信した system・user プロンプトの全文と応答の本文も含む），標準出力と標準エラーを log.txt に残す。
失敗に数えるのは，例外で終わった場合（main.py のエラー終了を含む）だけ（PLAN.md の修正3）。
検証の NG は失敗ではない。
試行の成否は runs/trials.json に追記する。失敗した試行も残し，やり直しで置き換えない。
すでに problem_decomposition.json か failed.json がある試行は飛ばす（途中から再開できるように）。
"""

import contextlib
import datetime
import io
import json
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))  # divergence_module/
sys.path.insert(0, os.path.join(ROOT, "src"))

RUNS = os.path.join(HERE, "runs")
N_TRIALS = 5
VERSIONS = [
    # (版, main.py に渡す引数)
    ("v1", ["--decomposition-prompt", "subir"]),
    # 提出済みの第2版（2026-10-19）は C7・IRW の追加より前に実行したので，再現には両方を無効にする
    ("v2", ["--decomposition-prompt", "v2", "--v2-disable", "IRW,C7"]),
]
ENV = {"DECOMPOSITION_MODEL": "gpt-5.5", "DECOMPOSITION_TEMPERATURE": "default"}


def _now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


class RecordingClient:
    """client.chat.completions.create を包み，呼び出しごとの記録を calls に残す。"""

    def __init__(self, inner):
        self._inner = inner
        self.calls = []
        self.chat = self
        self.completions = self

    def create(self, **kwargs):
        rec = {"started_at": _now(), "requested_model": kwargs.get("model"),
               "temperature": kwargs.get("temperature", "（送らない＝API の既定値）"),
               "response_format": kwargs.get("response_format"),
               "system_chars": len(kwargs["messages"][0]["content"]),
               "user_chars": len(kwargs["messages"][1]["content"]),
               # 送信したプロンプトの全文（2026-10-19 に追加。それ以前の runs/ の記録には無い）
               "system": kwargs["messages"][0]["content"],
               "user": kwargs["messages"][1]["content"]}
        try:
            resp = self._inner.chat.completions.create(**kwargs)
        except Exception as exc:  # noqa: BLE001
            rec.update(finished_at=_now(), ok=False, error=repr(exc))
            self.calls.append(rec)
            raise
        usage = getattr(resp, "usage", None)
        rec.update(finished_at=_now(), ok=True, response_model=getattr(resp, "model", None),
                   response_id=getattr(resp, "id", None),
                   usage=usage.model_dump() if hasattr(usage, "model_dump") else None,
                   # 応答の本文（第2版で 2 回目が失敗した場合も，1 回目の出力を記録として残すため）
                   content=resp.choices[0].message.content if resp.choices else None)
        self.calls.append(rec)
        return resp


def run_trial(version: str, args, n: int) -> dict:
    import llm_client
    import main as main_mod

    out = os.path.join(RUNS, version, f"run{n}")
    if os.path.exists(os.path.join(out, "problem_decomposition.json")) or \
            os.path.exists(os.path.join(out, "failed.json")):
        print(f"skip {out}")
        return {}
    os.makedirs(out, exist_ok=True)

    recorders = []

    def build_recording_client(config):
        rc = RecordingClient(llm_client.build_client(config))
        recorders.append(rc)
        return rc

    main_mod.build_client = build_recording_client
    argv = ["--condition", "C", "--stop-after", "decomposition", "--out-dir", out] + args
    started = _now()
    buf = io.StringIO()
    code = None
    error = None
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        try:
            code = main_mod.main(argv)
        except Exception:  # noqa: BLE001
            error = traceback.format_exc()
            print(error)
    finished = _now()
    with open(os.path.join(out, "log.txt"), "w", encoding="utf-8") as f:
        f.write(buf.getvalue())
    calls = [c for rc in recorders for c in rc.calls]
    with open(os.path.join(out, "calls.json"), "w", encoding="utf-8") as f:
        json.dump({"argv": argv, "env": ENV, "started_at": started, "finished_at": finished,
                   "exit_code": code, "calls": calls}, f, ensure_ascii=False, indent=2)
    ok = code == 0 and error is None and os.path.exists(os.path.join(out, "problem_decomposition.json"))
    trial = {"version": version, "run": n, "ok": ok, "exit_code": code, "started_at": started,
             "finished_at": finished, "n_api_calls": len(calls),
             "response_models": sorted({str(c.get("response_model")) for c in calls if c.get("ok")})}
    if not ok:
        with open(os.path.join(out, "failed.json"), "w", encoding="utf-8") as f:
            json.dump(dict(trial, log_tail=buf.getvalue()[-2000:]), f, ensure_ascii=False, indent=2)
    print(f"{version} run{n}: {'ok' if ok else 'FAILED'} ({len(calls)} API calls, {trial['response_models']})")
    return trial


def main() -> int:
    os.chdir(ROOT)
    os.environ.update(ENV)
    trials_path = os.path.join(RUNS, "trials.json")
    trials = []
    if os.path.exists(trials_path):
        with open(trials_path, encoding="utf-8") as f:
            trials = json.load(f)
    # 第1版と第2版を交互に実行する（同じ時期に実行するため）
    for n in range(1, N_TRIALS + 1):
        for version, args in VERSIONS:
            t = run_trial(version, args, n)
            if t:
                trials.append(t)
                os.makedirs(RUNS, exist_ok=True)
                with open(trials_path, "w", encoding="utf-8") as f:
                    json.dump(trials, f, ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
