"""
run_c7_once.py
==============
第2版に C7 を加えたプロンプト（全フラグ有効）を，run.py と同じ条件（gpt-5.5・IR_1215・既定の温度）で 1 回だけ実行する。
出力の形を確かめて先生に方針を確認するための試行であり，C7 の効果の比較には使わない（1 回だけのため）。
結果は runs_c7/v2c7/run1/ に書く（既存の runs/ は変更しない）。記録の内容は run.py と同じ。
divergence_module/ から実行する:

    .venv/bin/python experiments/decomposer_v2/run_c7_once.py
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import run  # noqa: E402

run.RUNS = os.path.join(HERE, "runs_c7")


def main() -> int:
    os.chdir(run.ROOT)
    os.environ.update(run.ENV)
    # 10-22 の実行は IRW の追加より前なので，再現には IRW を無効にする
    trial = run.run_trial("v2c7", ["--decomposition-prompt", "v2", "--v2-disable", "IRW"], 1)
    if trial:
        os.makedirs(run.RUNS, exist_ok=True)
        with open(os.path.join(run.RUNS, "trials.json"), "w", encoding="utf-8") as f:
            json.dump([trial], f, ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
