# 指導教員コメント（2026-10-12）への回答のための調査

回答案の本文は `docs/advisor_feedback_1012.md`。ここには、その根拠にした集計と複製を置く。
LLM API は呼んでいない。コード・プロンプト・`data/` は変更していない。

| ファイル | 内容 |
|---|---|
| `fig3_condB_keyword_plan.json` | 報告書の図3の元ファイル（`outputs/keyword_plan.json` の複製。`outputs/` は git 管理外） |
| `condB_nollm_keyword_plan.json` | 条件B を `--no-llm` で実行した出力（`outputs/B_nollm/`）。図3と同一の内容 |
| `condB_llm_keyword_plan.json` | 条件B を LLM ありで実行した出力（`outputs/B/`） |
| `ja_en_criteria.md` | 日本語と英語の検索語の対応の判定基準（集計の前に記録） |
| `count_parity.py` → `count_parity_results.md` | 指標1：単位ごとの ja と en の語数の一致（機械的に数える） |
| `build_ja_en_pairs.py` → `ja_en_pairs.csv`、`ja_en_results.md` | 指標2：意味の対応（標本、Claude による判定と理由） |

```bash
# divergence_module/ から
python experiments/advisor_feedback_1012/count_parity.py > experiments/advisor_feedback_1012/count_parity_results.md
python experiments/advisor_feedback_1012/build_ja_en_pairs.py
```
