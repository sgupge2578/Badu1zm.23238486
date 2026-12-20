# 部分問題版 IR の生成の確認（2026-12-21）

作業計画の 2（改訂案の S4 の 2 つ目の段階）。`src/subproblem_ir_builder.py` が、S4 のフィルターの後の IR（`ir_s4.json`）から、
使える分割軸の通常の部分問題ごとに部分問題版 IR をコードで作る。LLM は使わない。

## 形

| 項目 | 値 |
|---|---|
| session_id | 元の session_id に分割軸と部分問題の ID を付けたもの（例: `session-001/DP-001/SP-001`） |
| derived_from | 元の session_id・revision・pattern_id・subproblem_id |
| stage / revision | `subproblem`（指導教員に確認中の案）／ 1（解決策を書き込んだ版を 2 にする） |
| problem・objective・contradiction | 部分問題の content |
| 各 `*_root_explanation` | 部分問題の ir_evidence のうち、その項目の引用だけ（target_user・value も同じ。元の value の説明には「主菜のみ購入」など解決策の手がかりがあるため写さない） |
| target_user・value・extras・refs | 元の IR から写す |
| background | ir_evidence のうち background の引用をつないだもの（なければ空） |
| log・quality・objective_elements・contradiction_sentences・元の divergence_log | 写さない。divergence_log は新しく作り、コードが作ったことを記録する |
| subproblem | name・description・decomposition_axis・search_intent・constraints・scope_in・scope_out・goal_elements（ID だけ）・linked_ir_items・ir_evidence・quotes（problem・objective・contradiction の原文の引用）・分割軸の名前と観点 |

目標の要素を ID だけにしたのは、部分問題の点検の項目（受け持つ目標の要素と、引用した contradiction の文）を手順4 でコードが親の IR から作り、
部分問題版 IR をそのまま解く側に渡しても点検のものさしが見えないようにするため（12-07 の改訂の理由と同じ）。

保存先は `<実行の出力>/subproblem_ir/<分割軸>_<部分問題>.json` と一覧の `index.json`。`run_raw_flow(run_s4=True)` では、フィルターの後に続けて作る。

## 確認

```bash
cd divergence_module
.venv/bin/python experiments/subproblem_ir_check/build_and_check.py
```

`../s4_filter_check/runs/run1〜4/ir_s4.json` から作り、次を確かめた（結果は `summary.md`、作った IR は `runs/`）。

- 41 件（run1 11・run2 11・run3 9・run4 10）。統合課題とフィルターで使えなかった分割軸は対象外（今回は使えない軸なし）。
- objective_card と subproblem の文字列は、すべて親の IR にある（background は、つないだ結果が引用の並びと一致することを確かめた）。
- すべて `ir_loader` で読め、点検の項目を作る処理（`sentence_items`）も通る。
- 親の IR（`ir_s4.json`）は変わっていない（ハッシュで確認）。

## 気づいたこと

- background が空の部分問題版 IR が 19 件ある。target_user の説明は 41 件中 40 件が空（部分問題が target_user を根拠として引用することがほとんどないため）。設計どおり（根拠は空でもよい）。
- extras（「手作り志向・外食は極力回避」など 4 件）は、設計どおりすべての部分問題に写している。部分問題の外の情報も含むが、どの部分問題にも共通する前提として扱う。
- 部分問題版 IR にそのまま `sentence_items` を使うと、点検の項目は部分問題の objective と contradiction の content（LLM が書いた文）を句点で区切った文になる。改訂案の部分問題の点検の項目（受け持つ目標の要素と、引用した contradiction の文）とは別物なので、手順4 で親の IR から作る処理を書く。
