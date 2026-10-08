# 作業報告の図の素材

作業報告（2026-10-05〜08 の作業）の図に使う素材を、元のファイルから転記してまとめた。
各図の「取得元」は、`divergence_module/` からの相対パス（docs/ のファイルはリポジトリのルートから）で示す。

## 図2　固定の分割結果（DP-001 の部分問題 2 件）

取得元: `data/decompositions/IR_1215_decomposition_1005.json`（パターン DP-001）

| 項目 | SP-001 | SP-002 |
|---|---|---|
| name | 夕方の時間管理の最適化 | 料理にかかる時間の短縮 |
| description | 平日17時から20時の時間帯における家事と子どもとの時間の配分を最適化する方法を探る。 | 夕食準備にかかる時間を短縮するための具体的な方法や便利な調理器具について調査する。 |
| search_intent | 時間管理に関する文献や効率的な家事の方法について調査する。 | 料理効率化に関する文献や時短レシピについて探す。 |
| constraints | 平日17時に退社 / 保育園迎えの時間が固定 | 自炊を優先する価値観 / 夕食準備が18時から |

## 図3　作業1の動作確認での SP-001・SP-002 の検索語

取得元: `outputs/generated_ideas.json` の `keyword_plan`（2026-10-05 01:30:47 実行、条件 C、DP-001、分割結果は `data/decompositions/IR_1215_decomposition_1005.json`、gpt-4o-mini）。`outputs/` は git の管理外のため、このファイルはリポジトリには含まれない。

| 部分問題 | 日本語 | 英語 |
|---|---|---|
| SP-001 夕方の時間管理の最適化 | 家事時間, 時間管理, 育児支援, 生活効率, 親子関係 | time management, household tasks, parenting support, efficiency in daily life, family dynamics |
| SP-002 料理にかかる時間の短縮 | 料理効率化, 調理時間短縮, 時短レシピ, 家事支援, 食事準備 | cooking efficiency, meal preparation time reduction, time-saving recipes, household management, cooking tools |

## 図4　keyword_scope_check の SP-001 の検索語と判定（1 回分）

取得元: `experiments/keyword_scope_check/runs/DP-001_run1.json`（検索語）、`experiments/keyword_scope_check/annotations.csv`（判定と理由。上位概念のルールで見直した版）

判定: A＝範囲内、B＝同じパターン内の他の部分問題寄り、C＝他のパターンの観点寄り、D＝どの部分問題にも当たらない

| 言語 | 検索語 | 判定 | 寄っている部分問題 | 理由 |
|---|---|---|---|---|
| ja | 時間管理 | A | － | 検索意図「時間管理に関する文献」 |
| ja | 家事効率 | A | － | 検索意図「効率的な家事の方法」 |
| ja | 親子コミュニケーション | C | SP-006 | 関わりの質は SP-006 の焦点。SP-001 が扱うのは子どもとの「時間の配分」 |
| ja | 育児支援 | C | SP-006 | 育児支援は SP-006 の中心概念（子どもとの関わり）を含む上位概念（他パターン） |
| ja | 生活時間 | A | － | 説明「平日17時から20時の時間帯」の学術語 |
| en | time management | A | － | 検索意図「時間管理」 |
| en | household efficiency | A | － | 検索意図「効率的な家事」 |
| en | parent-child interaction | C | SP-006 | SP-006「子どもとの関わりを増やす」 |
| en | childcare support | C | SP-006 | 育児支援は SP-006 の中心概念（子どもとの関わり）を含む上位概念（他パターン） |
| en | daily routines | A | － | 説明「17時から20時の時間帯」の配分 |

## 図5　従来のプロンプトの、IR_1215 に寄った変換例の部分（抜粋）

取得元: `src/subproblem_keyword_generator.py` の `_build_prompt()`（コミット `28acf08` 時点。keyword_scope_check で使ったもの）

```
# 変換例
- 自炊負担 → 家事負担，調理負担，食生活
- 親子の情緒的関わり → 親子関係，親子コミュニケーション，育児支援
- 平日夕方の過ごし方 → 家事時間，生活時間，時間使用
- 罪悪感の軽減 → 育児不安，母親ストレス，心理的負担
- 栄養価の高い食事 → 食生活，栄養バランス，献立
```

同じプロンプトには、IR の要約（対象ユーザー・課題・矛盾・目的・提供価値）も文脈として渡していた。

## 図6　新方式（P0）で LLM に送った依頼文の全文（SP-001）

取得元: `src/subproblem_keyword_generator.py` の `_build_prompt()`（コミット `0417f0b` 以降、`--keyword-prompt P0`）に、`data/decompositions/IR_1215_decomposition_1005.json` の SP-001 を入れて組み立てたもの。プロンプトは乱数を含まないため、実験で送った文面と同じになる。

system:

```
あなたは文献調査と特許調査に詳しいリサーチャーです。出力はJSONのみとします。
```

user:

```
以下の問題を解決するためのアイデアを文献データベースや特許情報データベースで検索したいと思います．そのための検索キーワードを作成してください．

- 問題名: 夕方の時間管理の最適化
- 問題の説明: 平日17時から20時の時間帯における家事と子どもとの時間の配分を最適化する方法を探る。
- 分割軸: time_constraint
- 対応するIR項目: problem / objective
- 検索意図: 時間管理に関する文献や効率的な家事の方法について調査する。
- 制約条件: 平日17時に退社 / 保育園迎えの時間が固定

# 作成の条件
- 検索キーワードを観点（facet）ごとに分けてください。観点の数と名前はあなたが決めてください。
- 各観点に，日本語と英語の検索キーワードを付けてください。
- 制約条件は，抽象化した語（例：時間の制約）であれば検索キーワードに含めてかまいません。
  具体的な値（時刻・回数・人数など）は検索キーワードに含めないでください。
- 検索キーワードを AND / OR と括弧で組み合わせた検索式を作ってください。
  文献と特許のそれぞれについて，日本語と英語の検索式を作ってください。
  各検索式には，対象（文献 / 特許），言語（ja / en），検索の方向（どの研究分野・技術分野の方向から探すか），狙い（何を見つけたいか）を付けてください。
- 検索キーワードには入れないものの，言い換えや検索の拡張に使える関連語も挙げてください。

# 出力スキーマ（このJSONのみを出力）
{
  "facets": [
    {"facet": "観点名", "ja": ["..."], "en": ["..."]}
  ],
  "queries": [
    {"target": "文献", "lang": "ja", "direction": "検索の方向", "query": "(語1 OR 語2) AND 語3", "aim": "狙い"}
  ],
  "related_terms": {"ja": ["..."], "en": ["..."]}
}
```

## 図7　新方式（P0、gpt-5.5）の SP-001 の出力

取得元: `experiments/central_concept_check/runs/P0/DP-001_run1.json`（実験2、P0、1 回目）

### 観点別の検索語（6 観点）

| 観点 | 日本語 | 英語 |
|---|---|---|
| 時間制約・時間配分 | 時間管理, 時間配分, 生活時間, タイムマネジメント, 時間制約, 固定予定, スケジューリング, ルーティン, 段取り | time management, time allocation, time use, time constraints, fixed commitments, scheduling, daily routine, routine planning |
| 家事効率化 | 家事, 家事労働, 家庭内タスク, 家事効率化, 時短家事, 家事分担, 調理, 掃除, 洗濯 | housework, household chores, domestic labor, household tasks, household efficiency, time-saving housework, chore allocation, meal preparation, cleaning, laundry |
| 育児・親子時間 | 育児, 子育て, 子どもとの時間, 親子時間, 親子関係, 保育, 送迎, 家庭教育 | childcare, parenting, parent-child time, parent-child interaction, family time, daycare, pickup and drop-off, home education |
| 最適化・意思決定支援 | 最適化, 多目的最適化, タスク割当, 優先順位付け, 制約充足, 意思決定支援, 行動計画, 資源配分 | optimization, multi-objective optimization, task allocation, prioritization, constraint satisfaction, decision support, action planning, resource allocation |
| ワークライフバランス・働く親 | ワークライフバランス, 仕事と家庭, 仕事と育児, 共働き, 働く親, 就労親, 家庭生活 | work-life balance, work-family balance, work and family, work and childcare, dual-earner families, working parents, employed parents, family life |
| 支援技術・自動化 | 家庭管理アプリ, スケジュール管理システム, タスク管理システム, リマインダ, レコメンド, スマートホーム, 家電連携, 家庭内自動化 | household management application, schedule management system, task management system, reminder, recommendation, smart home, connected appliances, home automation |

### 検索式（全 8 本のうち、文献・日本語、文献・英語、特許・日本語の各 1 本目）

| 対象 | 言語 | 検索の方向 | 検索式 | 狙い |
|---|---|---|---|---|
| 文献 | ja | 家政学・生活時間研究・ワークライフバランス研究の方向 | `((時間管理 OR 時間配分 OR 生活時間 OR タイムマネジメント) AND (家事 OR 家事労働 OR 家事効率化 OR 家庭内タスク) AND (育児 OR 子育て OR 親子時間 OR 子どもとの時間) AND (時間制約 OR 固定予定 OR スケジューリング OR ワークライフバランス))` | 限られた家庭時間の中で、家事と子どもとの時間をどのように配分しているか、また効率化できるかに関する研究を見つける。 |
| 文献 | en | time-use studies, family studies, and work-family balance research | `((time management OR time allocation OR time use OR daily routine) AND (housework OR household chores OR domestic labor OR household tasks) AND (childcare OR parenting OR parent-child time OR family time) AND (time constraints OR fixed commitments OR scheduling OR work-family balance))` | Find studies on allocation of constrained household time between chores and parent-child time, especially for working parents. |
| 特許 | ja | 家庭向けスケジュール管理・タスク管理アプリケーションの技術分野 | `((スケジュール管理 OR タスク管理 OR 家庭管理 OR 生活支援) AND (家事 OR 育児 OR 子育て OR 家庭内タスク) AND (推薦 OR 提案 OR 最適化 OR 優先順位付け OR リマインダ) AND (システム OR 装置 OR アプリ OR プログラム))` | 家事や育児タスクを提示、推薦、優先順位付けする家庭向け管理システムやアプリの特許を見つける。 |

## 図8　SP-001 の検索語の比較：従来の方式と新方式（P0、gpt-5.5）

取得元: 従来の方式は `experiments/keyword_scope_check/runs/DP-001_run1.json`、新方式は `experiments/central_concept_check/runs/P0/DP-001_run1.json`、CiNii の件数は `experiments/central_concept_check/cinii_results.json`（2026-10-08 取得、lang=ja、関連度順）

### 検索語

| 方式 | 観点 | 日本語 | 英語 |
|---|---|---|---|
| 従来の方式（gpt-4o-mini、IR 要約＋変換例あり） | （観点なし） | 時間管理, 家事効率, 親子コミュニケーション, 育児支援, 生活時間 | time management, household efficiency, parent-child interaction, childcare support, daily routines |
| 新方式（P0、gpt-5.5） | 時間制約・時間配分 | 時間管理, 時間配分, 生活時間, タイムマネジメント, 時間制約, 固定予定, スケジューリング, ルーティン, 段取り | time management, time allocation, time use, time constraints, fixed commitments, scheduling, daily routine, routine planning |
| 〃 | 家事効率化 | 家事, 家事労働, 家庭内タスク, 家事効率化, 時短家事, 家事分担, 調理, 掃除, 洗濯 | housework, household chores, domestic labor, household tasks, household efficiency, time-saving housework, chore allocation, meal preparation, cleaning, laundry |
| 〃 | 育児・親子時間 | 育児, 子育て, 子どもとの時間, 親子時間, 親子関係, 保育, 送迎, 家庭教育 | childcare, parenting, parent-child time, parent-child interaction, family time, daycare, pickup and drop-off, home education |
| 〃 | 最適化・意思決定支援 | 最適化, 多目的最適化, タスク割当, 優先順位付け, 制約充足, 意思決定支援, 行動計画, 資源配分 | optimization, multi-objective optimization, task allocation, prioritization, constraint satisfaction, decision support, action planning, resource allocation |
| 〃 | ワークライフバランス・働く親 | ワークライフバランス, 仕事と家庭, 仕事と育児, 共働き, 働く親, 就労親, 家庭生活 | work-life balance, work-family balance, work and family, work and childcare, dual-earner families, working parents, employed parents, family life |
| 〃 | 支援技術・自動化 | 家庭管理アプリ, スケジュール管理システム, タスク管理システム, リマインダ, レコメンド, スマートホーム, 家電連携, 家庭内自動化 | household management application, schedule management system, task management system, reminder, recommendation, smart home, connected appliances, home automation |

### CiNii での件数

従来の方式はパイプラインと同じく日本語の検索語を 1 語ずつ、新方式は対象が「文献」の検索式を送った。

| 方式 | 送った検索語・検索式 | 件数 |
|---|---|---|
| 従来の方式 | `時間管理` | 1534 |
| 従来の方式 | `家事効率` | 0 |
| 従来の方式 | `親子コミュニケーション` | 50 |
| 従来の方式 | `育児支援` | 3272 |
| 従来の方式 | `生活時間` | 2941 |
| 新方式（P0） | `((時間管理 OR 時間配分 OR 生活時間 OR タイムマネジメント) AND (家事 OR 家事労働 OR 家事効率化 OR 家庭内タスク) AND (育児 OR 子育て OR 親子時間 OR 子どもとの時間) AND (時間制約 OR 固定予定 OR スケジューリング OR ワークライフバランス))` | 7 |
| 新方式（P0） | `((time management OR time allocation OR time use OR daily routine) AND (housework OR household chores OR domestic labor OR household tasks) AND (childcare OR parenting OR parent-child time OR family time) AND (time constraints OR fixed commitments OR scheduling OR work-family balance))` | 30 |
| 新方式（P0） | `((スケジューリング OR 最適化 OR タスク割当 OR 優先順位付け OR 制約充足) AND (家事 OR 家庭内タスク OR 育児 OR 子育て) AND (時間制約 OR 固定予定 OR 限られた時間) AND (意思決定支援 OR 行動計画 OR 生活支援))` | 0 |
| 新方式（P0） | `((scheduling OR optimization OR task allocation OR prioritization OR constraint satisfaction) AND (household tasks OR household chores OR childcare OR parenting) AND (time constraints OR fixed commitments OR limited time) AND (decision support OR action planning OR planning support))` | 11 |

| 方式 | 送った数 | 1 件以上 | 件数の合計 |
|---|---|---|---|
| 従来の方式 | 5 | 4 | 7797 |
| 新方式（P0） | 4 | 3 | 48 |

## 図9　固定の分割結果の SP-003 の name と description

取得元: `data/decompositions/IR_1215_decomposition_1005.json`（パターン DP-002）

| 項目 | 内容 |
|---|---|
| name | 手作りの納得感を維持するための工夫 |
| description | 手作り志向を維持しながらも、効率的に料理をするための工夫や方法を探る。 |

「納得感」は name にしか書かれていない。

## 図10　SP-003 の観点と検索語：base（name なし）と P0（name あり）

取得元: base は `experiments/faceted_keywords/runs/gpt-5.5/DP-002_run1.json`、P0 は `experiments/central_concept_check/runs/P0/DP-002_run1.json`（どちらも gpt-5.5、1 回目）

太字は、中心概念「手作りの納得感」に当たる語。判定には、実験前に登録した正規表現（`experiments/central_concept_check/central_concepts.json` の SP-003）を使った。正規表現に含めていない語（例: homemade feel、perceived homemade、authenticity）は、意味が近くても太字にしていない。

| | base の観点 | base の検索語 | P0 の観点 | P0 の検索語 |
|---|---|---|---|---|
| 1 | 手作り性・家庭調理 | ja: 手作り, 家庭料理, 自炊, ホームクッキング, 手料理, 内食<br>en: homemade, home cooking, home-cooked, scratch cooking, home-prepared meals, domestic cooking | **手作り感・納得感** | ja: 手作り, 手づくり, 自家製, 家庭料理, **手作り感**, 手作り志向, **納得感**, **満足感**, 本格感<br>en: homemade, home-made, home cooking, from scratch, scratch cooking, handmade, homemade feel, perceived homemade, authenticity, **satisfaction** |
| 2 | 効率化・時短 | ja: 時短, 調理時間短縮, 効率化, 省力化, 簡便調理, 手間削減<br>en: time saving, quick cooking, efficient cooking, labor saving, convenient cooking, reduced preparation time | 時短・効率化 | ja: 時短, 短時間調理, 効率化, 省力化, 簡便, 簡便調理, 調理時間短縮, 手間削減, 作り置き<br>en: time-saving, quick cooking, efficient cooking, convenience, convenient cooking, labor-saving, reduced preparation time, meal prep, batch cooking |
| 3 | 工程設計・下準備 | ja: 下ごしらえ, 下準備, 仕込み, 段取り, 作り置き, ミールプレップ, 一括調理<br>en: food preparation, pre-preparation, meal prep, batch cooking, mise en place, make-ahead cooking, cooking workflow | 調理工程の工夫 | ja: 下ごしらえ, 下処理, 段取り, 調理工程, 工程短縮, 同時調理, ワンポット, 電子レンジ調理, 半調理<br>en: preparation, pre-preparation, prep work, cooking process, process simplification, simultaneous cooking, one-pot cooking, microwave cooking, semi-prepared |
| 4 | 栄養バランス・健康 | ja: 栄養バランス, 栄養管理, 健康食, 献立設計, 食事バランス, 栄養最適化<br>en: nutritional balance, nutrition management, healthy diet, meal planning, balanced diet, nutrient optimization | 栄養バランス | ja: 栄養バランス, 栄養設計, 栄養管理, 健康的, 食事バランス, 献立設計, バランス食<br>en: nutritional balance, nutrition design, nutrition management, healthy diet, balanced diet, meal planning, balanced meal |
| 5 | レシピ・献立支援 | ja: 時短レシピ, 簡単レシピ, レシピ提案, 献立支援, 調理支援, 調理手順<br>en: quick recipe, easy recipe, recipe recommendation, menu planning, cooking assistance, cooking instructions | レシピ・献立 | ja: レシピ, 時短レシピ, 簡単レシピ, 献立, 家庭向けレシピ, 料理方法, 調理方法<br>en: recipe, quick recipe, easy recipe, meal plan, home recipe, cooking method, cooking procedure |
| 6 | 両立・トレードオフ解決 | ja: 両立, こだわり, 品質維持, **手作り感**, トレードオフ, 矛盾解決<br>en: trade-off, compatibility, quality maintenance, homemade quality, authenticity, contradiction resolution | 支援技術・製品 | ja: 調理支援, 調理器具, 調理家電, 自動調理, ミールキット, 食材キット, 調味料キット, 下処理済み食材<br>en: cooking support, cooking appliance, kitchen appliance, automatic cooking, meal kit, ingredient kit, seasoning kit, pre-cut ingredients, pre-prepared ingredients |

## 図11　実験3：SP-001 の部分問題 → 観点 → 検索式 → 件数 → 文献タイトル（P0、1 回目）

取得元: `experiments/central_concept_check/cinii_results.md` の「3. 報告用」（`cinii_report.py` で生成）

- 部分問題: **SP-001 夕方の時間管理の最適化** — 平日17時から20時の時間帯における家事と子どもとの時間の配分を最適化する方法を探る。
- 観点（6 件）: 時間制約・時間配分、家事効率化、育児・親子時間、最適化・意思決定支援、ワークライフバランス・働く親、支援技術・自動化

| 部分問題 | 観点（検索式に語が含まれる観点） | 検索式（文献） | 言語 | 件数 | 上位 3 件のタイトル |
|---|---|---|---|---|---|
| SP-001 夕方の時間管理の最適化 | 時間制約・時間配分、家事効率化、育児・親子時間、ワークライフバランス・働く親 | `((時間管理 OR 時間配分 OR 生活時間 OR タイムマネジメント) AND (家事 OR 家事労働 OR 家事効率化 OR 家庭内タスク) AND (育児 OR 子育て OR 親子時間 OR 子どもとの時間) AND (時間制約 OR 固定予定 OR スケジューリング OR ワークライフバランス))` | ja | 7 | 在宅勤務とワークライフバランス――コロナ禍における変化と課題――<br>乳幼児子育て中の雇用者のワークライフバランスに影響を及ぼす要因<br>生活時間を考慮した貧困分析 |
| SP-001 夕方の時間管理の最適化 | 時間制約・時間配分、家事効率化、育児・親子時間、ワークライフバランス・働く親 | `((time management OR time allocation OR time use OR daily routine) AND (housework OR household chores OR domestic labor OR household tasks) AND (childcare OR parenting OR parent-child time OR family time) AND (time constraints OR fixed commitments OR scheduling OR work-family balance))` | en | 30 | The impact of the overtime cap on working time and on time spent on housework and childcare in Japan<br>Reconsidering the Division of Household Labor: Incorporating Volunteer Work and Informal Support<br>The Intergenerational Transmission of Gender Roles: Children's Contribution to Housework in Germany |
| SP-001 夕方の時間管理の最適化 | 時間制約・時間配分、家事効率化、育児・親子時間、最適化・意思決定支援 | `((スケジューリング OR 最適化 OR タスク割当 OR 優先順位付け OR 制約充足) AND (家事 OR 家庭内タスク OR 育児 OR 子育て) AND (時間制約 OR 固定予定 OR 限られた時間) AND (意思決定支援 OR 行動計画 OR 生活支援))` | ja | 0 | （0 件） |
| SP-001 夕方の時間管理の最適化 | 時間制約・時間配分、家事効率化、育児・親子時間、最適化・意思決定支援 | `((scheduling OR optimization OR task allocation OR prioritization OR constraint satisfaction) AND (household tasks OR household chores OR childcare OR parenting) AND (time constraints OR fixed commitments OR limited time) AND (decision support OR action planning OR planning support))` | en | 11 | 1399. Parental Perceptions of the Childhood Vaccination Schedule and Combination Vaccines in the United States (US)<br>A Novel eDNA-Based Approach for Hybrid Detection: Implications for Conservation Management<br>Child Life Services |

観点「支援技術・自動化」は、文献向けの検索式には使われていない（特許向けの検索式でだけ使われている）。

## 図12　中心概念の候補に当てたまとめ方のルール

取得元: `experiments/ir_central_concepts/candidates.md` の「各候補に当てたルール」（未確定の案）。※の内容は同じファイルの「ルールで決まらなかった箇所」を参照。

| 候補 | 当てたルール | 結果 |
|---|---|---|
| CC-01 手作りへの納得感 | R1 | CC-02・CC-03 と合わせて M1 に（「手作りへの」「栄養への」は側面として記録） |
| CC-02 栄養への納得感 | R1、R2 | M1 に |
| CC-03 納得感（納得度） | R1（※1）、R2（※2） | M1 に |
| CC-04 仕事後の限られた時間 | R5（※3） | M2 |
| CC-05 送迎・調理・片付けをこなすこと | R3 | M3（構成要素: 送迎・調理・片付け） |
| CC-06 家事を減らすこと | なし（※4） | M5（扱いは未決） |
| CC-07 子どもとの情緒的な関わり | なし | M4 |
| CC-08 子どもと穏やかに関わる時間の確保 | R4（「穏やかに」）、R5（「30〜60分」）、R2（※5） | 「子どもと関わる時間の確保」。M4 にまとめるかは未決 |
| CC-09 栄養と納得感のある食事づくり | R2（※2・※6） | 「栄養と納得感」は M1 に、「食事づくり」は M3 にまとめる案（未決） |
| CC-10 必要最小限の片付け | R5（「必要最小限」）、R2 | 「片付け」は M3 の構成要素に。条件「必要最小限」 |
| CC-11 無理なく終えられること | R4 | 概念にしない（除外） |
