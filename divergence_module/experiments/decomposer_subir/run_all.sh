#!/bin/bash
# 問題分割プロンプトの比較（PLAN.md）。divergence_module/ から実行する。
# 4 条件 × 5 回。各実行の標準出力は runs/<条件>/run<N>/log.txt に残す。
set -u
cd "$(dirname "$0")/../.."
for N in 1 2 3 4 5; do
  for COND in legacy_mini legacy_55 subir_mini subir_55; do
    case $COND in
      legacy_*) PROMPT=legacy ;;
      subir_*)  PROMPT=subir ;;
    esac
    case $COND in
      *_mini) MODEL=gpt-4o-mini; TEMP=0.7 ;;
      *_55)   MODEL=gpt-5.5;     TEMP=default ;;
    esac
    OUT=experiments/decomposer_subir/runs/$COND/run$N
    if [ -f "$OUT/problem_decomposition.json" ]; then
      echo "skip $OUT"; continue
    fi
    mkdir -p "$OUT"
    echo "=== $COND run$N ($PROMPT, $MODEL)"
    DECOMPOSITION_MODEL=$MODEL DECOMPOSITION_TEMPERATURE=$TEMP \
      .venv/bin/python src/main.py --condition C --decomposition-prompt $PROMPT \
      --stop-after decomposition --out-dir "$OUT" > "$OUT/log.txt" 2>&1
    tail -3 "$OUT/log.txt"
  done
done
