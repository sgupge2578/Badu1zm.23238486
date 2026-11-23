# 問題分割プロンプト第1版と第2版の比較（2026-10-19）

問題分割プロンプトの第1版（`--decomposition-prompt subir`）と第2版（`--decomposition-prompt v2`、変更点 C1a〜C6 をすべて有効。2026-10-21 に追加した C7 はない）を、gpt-5.5・IR_1215 で 5 回ずつ実行して比べた。
計画は `PLAN.md`（実行の前にコミット）、結果は `results.md`。

## ファイル

| ファイル | 内容 |
|---|---|
| `PLAN.md` | 条件・指標・判定プロンプトの全文・人による確認の抽出方法（実行前の修正を含む） |
| `run.py` | 生成（第1版と第2版を交互に 5 回ずつ）。`runs/<v1|v2>/run<N>/` に出力・`log.txt`・`calls.json`（モデルの識別子・時刻・応答の本文。2026-10-19 の修正後は送信したプロンプトの全文も）を残す |
| `evalcommon.py` | 判定と集計の共通の処理（判定の項目の作成、版の情報を除いた入力、多数決） |
| `judge.py` | gpt-4.1 による判定（J1〜J4、各 3 回）。記録は `judgments/<判定>.jsonl`。gpt-4.1 は 2027-01-14 に提供終了のため、それ以降は再実行できない（記録として残す） |
| `analyze.py` | 集計。`analysis.md`（表）と `analysis.json` |
| `sample_human.py` | 人による確認用の抽出。`human_check.csv`（判定を伏せたもの）と `human_check_key.csv` |
| `kappa.py` | `human_check.csv` の記入後に、人と LLM の一致率・κ 係数・混同行列を `human_check_results.md` に書く |
| `dump_prompts.py` | 第2版のプロンプトの全文（2 回分）を `prompt_v2_full.md` に書く |

テスト（合成データだけを使う）は `divergence_module/tests/` にある。

## 再実行の手順（divergence_module/ から）

```bash
.venv/bin/python -m unittest discover -s tests
.venv/bin/python experiments/decomposer_v2/run.py
.venv/bin/python experiments/decomposer_v2/judge.py
.venv/bin/python experiments/decomposer_v2/analyze.py
.venv/bin/python experiments/decomposer_v2/sample_human.py
.venv/bin/python experiments/decomposer_v2/dump_prompts.py
# human_check.csv の human_label を記入したあと
.venv/bin/python experiments/decomposer_v2/kappa.py
```

`run.py` と `judge.py` は、すでにある試行・判定を飛ばすので、途中から再開できる。

## human_check.csv の記入方法

- `human_label` に、`choices` の列にあるラベルの値（例：`target`）か表示名（例：`達成する対象を含む`）を書く。
- 判定の基準は `question` の列、判定の対象は `input` の列にある（LLM に渡したものと同じ）。
- 版と LLM の判定は `human_check_key.csv` にあるので、記入が終わるまで開かない。
