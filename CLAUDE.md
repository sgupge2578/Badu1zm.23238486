# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 研究コンテキスト

研究の背景・方針・作業計画は @docs/research_context.md を参照すること。
詳細な経緯が必要な場合のみ docs/reference/研究成果まとめ_0830.md を読むこと。

## 概要

コードはすべて `divergence_module/` にある。これは「生成AIを用いたソフトウェア企画支援ツール」の **3 番目の工程（発散）** を担うモジュールである。入力は前段の工程（1. 問題意識抽出、2. 根拠付与）が作る **IR（中間表現）** で、外部情報源（CiNii、今後は Scopus・特許DB）は**補助的な材料**として使う。出力はソフトウェア企画案 3〜5 件の JSON と Markdown で、後続の評価・収束モジュールが読み込む。

最重要の設計方針: **生成案は IR の課題・目的・矛盾・根拠から逸脱しない。** 各 `Idea` には `linked_ir_items`、`trace_reason`、`source_ids` / `source_titles`、`idea_seed`、`novelty_reason`、`feasibility_note` を必ず持たせる。生成ロジックを変更する際も、これらの項目が埋まるようにすること。

コードのコメント・docstring・CLI メッセージ・README は日本語で書かれている。この慣習に従うこと。

## コマンド

すべて `divergence_module/` から実行する。`data/IR_1215.jsonl` や `outputs/` などの既定パスがここからの相対パスになっているため。ローカルの venv は `divergence_module/.venv` にある。

```bash
cd divergence_module
pip install -r requirements.txt

# 条件C（既定）: 問題分割 → 部分問題ごとの検索語。手動 CSV の情報源を使う（既定）
python src/main.py --ir data/IR_1215.jsonl --sources data/sources.csv --source-type CiNii --num-ideas 5

# 条件C: 保存済みの分割結果を読み込む（問題分割を再実行しない）。--pattern-id 省略時は先頭のパターン
python src/main.py --decomposition-json data/decompositions/IR_1215_decomposition_1005.json --pattern-id DP-002

# 条件B: IR 全体から検索語を生成（問題分割は実行しない）。--no-llm でも最後まで動く
python src/main.py --condition B
python src/main.py --condition B --no-llm

# 全出力を 1 つのディレクトリへ（同じ条件の複数回実行用）。検索語の生成までで終了する
python src/main.py --decomposition-json data/decompositions/IR_1215_decomposition_1005.json \
    --pattern-id DP-001 --stop-after keywords --out-dir outputs/scope_check/DP-001_run1

# CiNii Research 自動検索（.env に CINII_APP_ID が必要。ネットワーク接続も必要）
python src/main.py --fetch cinii --cinii-queries 4 --cinii-count 10 --max-sources 12 --num-ideas 5

# モジュール単体の動作確認（__main__ ブロックあり）
python src/ir_loader.py data/IR_1215.jsonl
python src/source_loader.py data/sources.csv CiNii
```

出力先は既定で `outputs/`。`--out-dir` を指定すると全出力（`--fetch cinii` 時の `sources_fetched.csv` を含む）がその下に書き出される。個別の `--out-*` / `--save-fetched` を明示した場合はそちらが優先される。`--stop-after keywords` は検索語の生成・保存までで終了する（CiNii へのアクセスも行わない）。`--stop-after decomposition` は問題分割の保存までで終了する（条件 C のみ）。

検証用の実験は `experiments/<名前>/` に置く（実行結果の複製・判定データ・集計スクリプト・README）。`outputs/` は git 管理外なので、根拠として残す結果はここへ複製する。

テストは問題分割の第2版と IRW の最小限のものだけがある（標準の unittest。LLM は呼ばない。IRW のテスト `tests/test_ir_passthrough.py` は架空の IR と偽のクライアントを使う）。リンター設定、ビルド手順はない。

```bash
.venv/bin/python -m unittest discover -s tests -v
```

## 設定

`src/config.py` が `.env` を読み込み、`AppConfig` を組み立てる。キーは `OPENAI_API_KEY`、`OPENAI_BASE_URL`（任意の OpenAI 互換エンドポイント）、`OPENAI_MODEL`（既定 `gpt-6-luna`。2026-11-23 に gpt-4o-mini から変更。経緯は `divergence_module/experiments/model_migration/`）、`LLM_TEMPERATURE`（既定は未設定＝temperature を送らない。`default` も同じ。数値を書けばその値を送る）、`LLM_MAX_JSON_RETRIES`（JSON 生成失敗時の再試行回数、既定 2）、`IR_COPY_MAX_RETRIES`（IRW で出力が入力の IR を写せていなかったときの再試行回数、既定 2。`LLM_MAX_JSON_RETRIES` とは別に数える）、`CINII_APP_ID`、`KEYWORD_MODEL`（検索語生成だけに使うモデル。既定は `OPENAI_MODEL`）、`KEYWORD_TEMPERATURE`（検索語生成の温度。既定は `LLM_TEMPERATURE`）、`DECOMPOSITION_MODEL` / `DECOMPOSITION_TEMPERATURE`（問題分割だけに使うモデルと温度。既定は `OPENAI_MODEL` / `LLM_TEMPERATURE`）、`FILTER_MODEL` / `FILTER_TEMPERATURE`（問題分割のフィルター（8要件）の LLM 判定だけに使うモデルと温度。`config.for_filter()`。既定は `OPENAI_MODEL` / `LLM_TEMPERATURE`）。空文字は未設定として扱われ、既定値が使われる。gpt-6-luna・gpt-5.5 など gpt-5 系以降・o 系は既定値以外の temperature を受け付けないため、工程別の温度も `default` とし、temperature を送らない（`AppConfig.temperature` が None なら `llm_client.chat()` は送らない）。API の応答に入っていた実際のモデルの識別子は `llm_client.response_models()` に集め、`generated_ideas.json` の `llm_response_models` に記録する。検索語生成は `config.for_keywords()` で得た設定を使う。**`.env` は読まないこと**（`.claude/settings.json` で拒否設定済み。このルールは `.env.example` にも当たる）。

## アーキテクチャ

`src/main.py` が直列のパイプラインを実行する。`--condition`（`B` / `C`、既定 `C`）で評価実験の条件を切り替える。条件 B は手順 2 を飛ばし、手順 3 で IR 全体から検索語を作る。条件 C は手順 2 の分割結果を手順 3 に渡す。`main.py` が `src/` を `sys.path` に追加しているため、モジュール同士はトップレベル名で import している（`from models import ...`）。スクリプトは `-m` ではなく `python src/<file>.py` で実行すること。

1. `ir_loader`: IR を解析して 1 件を選び（`stage=evidence` を優先）、その `ObjectiveCard` を返す。パーサーは意図的に寛容にしてある。実際の IR ファイルは厳密な JSONL ではなく、整形済み JSON や JSON の連結になっている。`*_explanation` と `*_root_explanation` の両方のキー名を受け付け、`objective_card` に近い dict を再帰的に探索し、欠損キーは補完する。
2. （条件 C のみ）`problem_decomposer`: IR を複数の分割パターン（部分問題の集合）に分ける LLM エージェント。結果は `outputs/problem_decomposition.{json,md}` に書き出す。プロンプトは `--decomposition-prompt` で選ぶ（`subir`＝既定で第1版、`legacy`＝2026-10-14 までの版で比較用、`v2`＝第2版）。第2版は `src/problem_decomposer_v2.py` にあり、変更点 C1a〜C7 と IRW を `--v2-disable C1a,C5` のようにフラグで無効にできる（既定はすべて有効。C7 は 2026-10-21 に追加した、1 回目の目標の要素を JSON のまま 2 回目に渡す変更で、提出済みの第2版の結果は C7 なしで得たもの。すべて無効にすると第1版と同じプロンプト・処理・出力スキーマになり、`tests/` で確かめている）。IRW（2026-10-26。`docs/research_context.md` の設計の中心となる考え方 15、案B）は、呼び出し 1・2 に IR のレコード全体（`IRRecord.raw`）を JSON のまま渡し、`objective_card.objective_elements`（呼び出し 1）と最上位の `problem_decomposition`（呼び出し 2）を追加した IR 全体を出力させる。出力は `ir_passthrough.compare_ir()` で一字一句照合し（正規化なし。配列は順番も比べる。キーの順番の違いは記録だけ）、一致しなければ同じプロンプトで再試行し、上限でエラー終了する（元の値での上書きはしない）。LLM 呼び出しの入力は IR だけとし、C5 の contradiction の文の一覧も、呼び出し 1 の後にコードが `objective_card.contradiction_sentences` として IR に追加してから呼び出し 2 に渡す。結果は `ir_decomposed.json`（IR（v2）。後処理の結果と `divergence_log` を含む）と `ir_copy_check.json`（全試行の生の出力・finish_reason・食い違った項目）に保存し、`problem_decomposition.json` は書かない（md は IR（v2）から作る）。C7 は IRW に吸収され、IRW が有効なときは使わない。提出済みの第2版の再現は `--v2-disable IRW,C7`。第2版の出力の統合課題（`subproblem_type=integration`）は、既定では後段へ渡さない（`--include-integration` で渡す。第1版の出力には影響しない）。`subir` は部分問題を元の IR と同じ項目名を持つ「小さな IR」として出力させる（`problem` / `objective` / `contradiction` は内容 `content` と原文の引用 `quotes`、ほかに `goal_elements`・`scope_in`・`scope_out`・`ir_evidence`）。`target_user`・`value`・`background` は LLM に書かせず、コードで元の IR から写す。出力には分割エージェントの作業メモ `ir_analysis`（objective の要素。評価の中心概念とは別物）と、プログラムによる検証結果 `validation`（引用が原文の一部か・件数・目標の要素の割り当て・ID の重複）が付く。ID はコードで全パターン通しの連番に振り直す。モデルと温度は `DECOMPOSITION_MODEL` / `DECOMPOSITION_TEMPERATURE`（`config.for_decomposition()`）。**設計上、ルールベースの代替を持たない**ため、LLM が無いとこの工程でエラー終了する。`--decomposition-json` を指定すると分割を実行せず、`load_any_decomposition_json()` で保存済みの結果を読み込む（LLM 出力と同じ正規化を通す。IRW の `ir_decomposed.json` も読める）。続いて `pattern_selector.select_pattern()` が `--pattern-id`（未指定なら先頭）のパターンを 1 つ選ぶ。これは作業2の選択機能で置き換える予定の最小実装。パターン ID は分割の実行ごとに内容が変わる点に注意。
3. 検索語生成。結果は `KeywordPlan`（`models.py`）にまとめ、`outputs/keyword_plan.{json,md}` に書き出す。
   - 条件 B: `keyword_generator.generate_keywords()` が IR 全体から `{"ja": [...], "en": [...]}` を生成する。LLM が無ければルールベースにフォールバックし、LLM 出力の後ろに辞書語（`_to_cinii_academic_terms`）を足して補強する。
   - 条件 C: `subproblem_keyword_generator.generate_subproblem_keywords()` が部分問題ごとに LLM を 1 回呼ぶ。入力は部分問題の項目だけ（description・decomposition_axis・linked_ir_items・search_intent・constraints。`PROMPT_FIELDS`）で、**IR の要約と変換例は渡さない**。依頼文は指導教員と決めた文面（`_REQUEST`）で、検索語の内容を誘導する例はプロンプトに入れない。出力は観点（facet）別の検索語（`KeywordFacet`、観点名は LLM が決める）、AND/OR の検索式（`SearchQuery`：対象・言語・検索の方向・狙い。保存のみで検索には未使用）、関連語。制約条件は抽象化した語なら検索語に含めてよく、具体的な値は部分問題側に残す。`--keyword-prompt` でプロンプト条件を切り替えられる（`base`＝既定で name なし / `P0`＝name を「問題名」として追加 / `P1`＝中心概念の特定・解釈・言い換えを先に出力 / `P2`＝`central_concept_analyzer.py` で中心概念・重要度・根拠（linked_ir_items の IR 本文との対応）を出してから生成する 2 段階）。P1・P2 の中心概念は `SubProblemKeywords.central_concept` に保存される。比較結果は `experiments/central_concept_check/`。`SubProblemKeywords.ja/en` は観点別の語を観点をまたいで交互に並べた派生値で、`pattern_id` と `subproblem_id` で由来を保持する。**ルールベース代替も辞書語の補強も持たず**、LLM が無い・失敗・観点や検索式が無い・語数不足（各言語 3 語未満）の場合はエラー終了する。
   - 後続工程へは `KeywordPlan.downstream_keywords()` の `{"ja": [...], "en": [...]}` を渡す。条件 B では `ir_keywords` と同じ。条件 C では部分問題をまたいで 1 語ずつ交互に並べる（CiNii 検索は先頭から `--cinii-queries` 語しか使わないため）。出力 JSON では `downstream_keywords` とその説明 `downstream_keywords_note` に書く（2026-10-12 以前の出力では `merged` というキー名）。種抽出・企画案生成はまだ部分問題を直接受け取らない（作業5・6）。
4. 情報源の取得。どちらの経路も共通の `Source` dataclass（`source_id, source_type, title, abstract, keywords, url`）を返すため、以降の処理は情報源の種類に依存しない。
   - `source_loader` は CSV を読み込む（`--fetch csv`）。
   - `source_fetcher` は CiNii Research の OpenSearch API を呼ぶ（`--fetch cinii`）。CiNii は複数語のクエリを AND 結合するため、キーワードを 1 語ずつ検索し、結果をマージして CRID で重複を除く。生レスポンスは `data/cache/cinii_<hash>.json` にキャッシュされ、マージ結果は `--save-fetched` に書き出される。Scopus や特許DB を追加する場合も同じパターンに従う。`Source` へ正規化する取得関数を書き、`--fetch` に選択肢を追加する。
5. `idea_seed_extractor`: 各情報源の知見を、IR の解決にどう転用できるかを示す `IdeaSeed` に変換する。
6. `idea_generator`: `build_prompt()` は必須の 6 要素を必ず含めること。IR の要約、IR の各項目、情報源・種・キーワード、発散観点（ユーザー価値型 / 矛盾解消型 / 技術活用型 / …）、出力 JSON スキーマ、注意事項の 6 つ。`_coerce_idea` が LLM の出力を `Idea` に正規化する。`num_ideas` は 3〜5 にクランプされる。
7. `output_writer`: `GeneratedIdeas`（`models.py`）を `outputs/` 配下に JSON と Markdown で書き出す。`outputs/` は gitignore 対象。

**LLM とルールベースの切り替え:** `AppConfig.use_llm`（API キーが設定されているときだけ true）が唯一の分岐点。各エージェントには `client` が渡され、LLM を使わないときは `None` になる。`problem_decomposer` と `subproblem_keyword_generator` 以外の工程は、その場合ルールベース生成にフォールバックする。したがって `--no-llm` や API キー未設定で最後まで動くのは条件 B だけで、条件 C はエラー終了する。どちらの経路で実行されたかは、出力の `generator_mode` に記録される。JSON を必要とする LLM 呼び出しはすべて `llm_client.chat_json()` を経由する。この関数はコードフェンスを除去し、最も外側の括弧を抽出し、失敗時は再試行する（`max_json_retries`）。

## データ

- `data/IR_1215.jsonl`: 前段の工程から提供された実際のサンプル IR。
- `data/sources.csv`: 手作りのサンプル情報源（CiNii / Scopus / Patent）。URL は example.org。abstract にカンマを含むため、CSV のクォートを崩さないこと。
- `data/decompositions/`: 保存済みの問題分割結果。`--decomposition-json` で読み込み、同じ分割で条件 C を再実行するのに使う。
- `data/sources_fetched_cinii*.csv` と `data/cache/`: 実際の CiNii 取得結果をコミットしたスナップショット。`--fetch csv --sources ...` で指定すれば、オフラインでも同じ条件で再実行できる。

## 開発環境と運用

- 実行環境は **Python 3.8**（AWS Cloud9 と揃えている）。3.9 以降の構文は使わない。
  - 使わない: `match` 文、`list[str]` / `dict[str, int]` などの組み込み型ジェネリクス、`X | Y` の型ヒント、`str.removeprefix()`
  - 代わりに `typing` の `List`、`Dict`、`Optional`、`Union` を使う
- `requirements.txt` にパッケージを追加・更新する場合は、Python 3.8 に対応したバージョンを指定する
- 開発はローカル（Mac）で行い、`git push` する。本番実行は AWS Cloud9 で `git pull` してから行う。Cloud9 側では直接編集しない
- 絶対パス（`/Users/...` や `/home/ec2-user/...`）をコードに書かない
