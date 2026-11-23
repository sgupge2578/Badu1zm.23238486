# モデルの置き換え（2026-11-23）

OpenAI のモデル廃止に合わせて、代替モデルが本システムの呼び出し方で使えるかを確かめ、既定のモデルを gpt-4o-mini から gpt-6-luna に替えた。
方針と理由は `docs/research_context.md` の「使用する LLM のモデル」。

## 廃止予定（OpenAI の Deprecations のページ、2026-11-23 に確認）

| モデル | 本システムでの使用 | 提供終了 | 推奨の代替 |
|---|---|---|---|
| gpt-5・gpt-5-mini・gpt-5-nano・gpt-5-pro・o3・o3-pro | 使っていない | 2026-12-11 | gpt-6.1-sol・gpt-6.1-terra・gpt-6-luna |
| gpt-4o-mini（`gpt-4o-mini-2024-07-18`） | 既定のモデル | 2027-01-14 | gpt-6-luna |
| gpt-4.1（`gpt-4.1-2025-04-14`） | 判定（decomposer_v2・decomposition_8req） | 2027-01-14 | gpt-6-luna |
| gpt-5.5 | 問題分割・検索語生成 | 一覧になし | － |

## 呼び出しの確認（`check_models.py`、結果は `check_result.json`）

```bash
# divergence_module/ から
.venv/bin/python experiments/model_migration/check_models.py
```

| モデル | temperature 0.7 | temperature 0 | 送らない | JSON モード | 日付付きのスナップショット |
|---|---|---|---|---|---|
| gpt-6-luna | 使えない | 使えない | 使える（約 2 秒） | 使える | なし |
| gpt-5.5 | 使えない | 使えない | 使える | 使える | `gpt-5.5-2026-04-23` |
| gpt-6.1-sol | 使えない | 使えない | 使える | 使える | なし |

3 つとも「Only the default (1) value is supported」で拒まれた。そのため、全体の温度 `LLM_TEMPERATURE` の既定値を「送らない」にした。

## パイプラインの確認（`run_c/`）

gpt-6-luna（既定）と gpt-5.5（検索語生成。`.env` の設定）で、条件 C を最後まで 1 回実行した。分割は保存済みのもの、情報源は手動の CSV を使い、CiNii にはアクセスしていない。

```bash
OPENAI_MODEL=gpt-6-luna LLM_TEMPERATURE=default .venv/bin/python src/main.py \
    --decomposition-json data/decompositions/IR_1215_decomposition_1005.json --pattern-id DP-002 \
    --sources data/sources.csv --source-type CiNii --num-ideas 5 --out-dir experiments/model_migration/run_c
```

- 種 4 件と企画案 5 件が出た（mode=llm、所要約 2 分 20 秒）。5 件とも linked_ir_items・trace_reason・source_ids・idea_seed・novelty_reason・feasibility_note が埋まっていた。
- `llm_response_models` には `{"gpt-5.5": ["gpt-5.5-2026-04-23"], "gpt-6-luna": ["gpt-6-luna"]}` が記録された。
- 動作の確認だけで、品質の比較はしていない。
