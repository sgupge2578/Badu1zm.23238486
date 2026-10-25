# 実験計画：問題分割第2版の IRW（案B）の動作確認（2026-10-26）

この計画は実行の前にコミットする。実行後に変更する場合は、変更した箇所と理由を末尾に追記する。

## 目的

IRW（設計の中心となる考え方 15、案B）が実際のモデルで動くことを確かめ、LLM が入力の IR を一字一句写せる割合を測る。

**分割の質の評価と、第2版（IRW なし）との比較はしない。** 分割の質は、8 要件の枠組みができてから評価する。

## 条件

| 項目 | 値 |
|---|---|
| 実行するコマンド | `main.py --condition C --stop-after decomposition --decomposition-prompt v2`（IRW 有効。そのほかのフラグは既定のまま） |
| モデル | `DECOMPOSITION_MODEL=gpt-5.5` |
| 温度 | 既定（`DECOMPOSITION_TEMPERATURE=default`。temperature を送らない） |
| 写しの再試行 | `IR_COPY_MAX_RETRIES=2`（1 回の呼び出しにつき最大 3 回試す） |
| JSON の再試行 | `LLM_MAX_JSON_RETRIES=2`（既定値。`.env` の値によらないよう、`run.py` で環境変数として指定する） |
| IR | `data/IR_1215.jsonl` |
| 回数 | 5 回。順に実行する |

## 手順（divergence_module/ から）

```bash
.venv/bin/python -m unittest discover -s tests          # 実行の前に、すべてのテストが通ることを確かめる
.venv/bin/python experiments/decomposer_irw/run.py      # 5 回実行する
.venv/bin/python experiments/decomposer_irw/analyze.py  # analysis.json と results.md を書く
```

- `run.py` は `main.py` を同じプロセスで呼び出す。LLM クライアントを `experiments/decomposer_v2/run.py` の `RecordingClient` で包み、送ったプロンプトと応答を記録する。
- 結果は `runs/run<N>/` に置く。中身は `ir_decomposed.json`・`ir_copy_check.json`・`problem_decomposition.md`・`calls.json`・`log.txt` で、失敗した回は `failed.json` も置く。実行の一覧は `runs/trials.json` に残す。
- すでに `ir_decomposed.json` か `failed.json` がある回は飛ばす（途中から再開するため）。失敗した回をやり直して置き換えることはしない。

## 記録する項目

| 区分 | 項目 | 記録する場所 |
|---|---|---|
| 写し（呼び出しごと） | 試行の回数、何回目に一致したか、1 回目で一致したか、食い違いの件数・種類・場所、finish_reason、completion_tokens と reasoning_tokens、所要時間 | `ir_copy_check.json`（`calls.json` にも応答ごとの記録がある） |
| 出力されたか | 目標の要素の件数、パターンの数、通常の部分問題と統合課題の数、既存の検証の値（引用・contradiction の文・overlaps・引用の組。質ではなく、出力されたかの確認として） | `ir_decomposed.json` |
| 実行 | 成功したか、終了コード、応答のモデルの識別子、元の IR ファイルのハッシュが実行の前後で変わっていないか | `trials.json`・`calls.json` |

`analyze.py` は、これらを `analysis.json` にまとめる。

## 報告する値（results.md に書くのはこれだけ）

1. **呼び出しごとの、1 回目で写しに成功した割合と、最終的に成功した割合**
   - 分母は、その呼び出しを行った回の数とする。呼び出し 1 で写しに失敗した回は呼び出し 2 を行わないので、呼び出し 2 の分母は小さくなることがある。
   - 「写しに成功」は、照合で不一致が 0 件だったこととする。キーの順番の違い（`key_order_changed`）は不一致に数えない。ただし件数は別に報告する。
2. **食い違いの種類別の件数と場所**
   - すべての試行の不一致を、種類（changed・type・missing・extra・duplicate_key・addition_missing）ごとに数える。
   - 場所は、呼び出し・試行と組にして一覧にする。
3. **写しに失敗して終了した回数**
   - 終了の理由を、「写しの失敗（上限まで一致しなかった）」「JSON として読めなかった」「そのほか（API のエラーなど）」に分けて数える。
4. **目標の要素・パターン・部分問題が出力されたか**
   - 回ごとに、目標の要素の件数、パターンの数、通常の部分問題と統合課題の数を示す。
   - 写しに失敗して終了した回は、最後の試行の出力に含まれていたかを示す（IR（v2）は作られないため）。

## 失敗の扱い

- 写しの失敗などでエラー終了した回も、5 回のうちに数え、記録を残す。
- 成功するまで実行を追加することはしない。

## 合格・不合格の基準

設けない。写せる割合を測ることが目的のため。
