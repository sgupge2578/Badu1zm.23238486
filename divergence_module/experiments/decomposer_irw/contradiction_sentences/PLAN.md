# 実験計画：IRW（案B）の動作確認 — contradiction の文の一覧を IR に入れた版（2026-10-26）

この計画は実行の前にコミットする。実行後に変更する場合は、変更した箇所と理由を末尾に追記する。

## この版で変えたこと

前回（`../PLAN.md`、結果は `../runs/` と `../results.md`）からの変更は次の 1 点だけである（`docs/research_context.md` の方針 15、2026-10-26 改訂）。

- C5 の contradiction の文の一覧を、プロンプトの補助の節（「# contradiction の文」）としてではなく、呼び出し 1 の照合の後にコードが `objective_card.contradiction_sentences`（contradiction の直後）として IR に追加してから、呼び出し 2 に渡す。
  - 呼び出し 2 の照合の期待値は、一覧を追加した後の IR とする。
  - 呼び出し 2 のプロンプトでは、contradiction の quotes を、入力IRの一覧から 1 文ずつそのまま選ばせる。
  - 呼び出し 1 のプロンプトは変えていない（前回の run1 で送ったものと一字一句同じであることを、テストで確かめた）。

前回の 5 回の結果は、この変更より前の記録として残す（上書きしない）。

## 目的・条件・記録する項目・報告する値・失敗の扱い・基準

前回の `../PLAN.md` と同じとする。要点は次のとおり。

- **目的:** IRW の動作確認と、LLM が IR を写せる割合の計測。分割の質の評価や、第2版との比較はしない（前回の結果との比較もしない）。
- **条件:** `main.py --condition C --stop-after decomposition --decomposition-prompt v2`（IRW 有効。そのほかのフラグは既定のまま）、`DECOMPOSITION_MODEL=gpt-5.5`、temperature は既定、`IR_COPY_MAX_RETRIES=2`、`LLM_MAX_JSON_RETRIES=2`、IR_1215、5 回を順に実行する。
- **記録する項目:** `../PLAN.md` の「記録する項目」の表のとおり。
- **報告する値:** 呼び出しごとの、1 回目で写しに成功した割合と最終的に成功した割合／食い違いの種類別の件数と場所／写しに失敗して終了した回数／目標の要素・パターン・部分問題が出力されたか。数え方は `../PLAN.md` と同じ。
- **失敗の扱い:** エラー終了した回も 5 回のうちに数え、記録を残す。成功するまで実行を追加しない。
- **合格・不合格の基準:** 設けない。

## 手順（divergence_module/ から）

```bash
.venv/bin/python -m unittest discover -s tests
.venv/bin/python experiments/decomposer_irw/run.py contradiction_sentences
.venv/bin/python experiments/decomposer_irw/analyze.py contradiction_sentences
.venv/bin/python experiments/decomposer_irw/contradiction_sentences/dump_prompts.py
```

- 結果は `contradiction_sentences/runs/run<N>/` に置き、実行の一覧は `contradiction_sentences/runs/trials.json` に残す。
- 集計は `contradiction_sentences/analysis.json` と `contradiction_sentences/results.md` に書く。
- 新しい run1 で実際に送ったプロンプトの全文を `contradiction_sentences/prompt_irw.md` に書き出す。書き出す前に、コードで組み立てたものと一字一句一致することを確かめ、末尾に前回（`../appendix/prompt_irw.md`）から変わった箇所の一覧を付ける。
