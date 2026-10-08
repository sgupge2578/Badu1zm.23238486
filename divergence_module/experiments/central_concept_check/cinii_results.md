# CiNii で取得できる文献（実験3）

- 各条件の run1（SP-001 は DP-001_run1、SP-003 は DP-002_run1）の、対象が「文献」の検索式
- パラメータ: lang=ja、sortorder=4（関連度順）、count=3

## 1. 条件ごとの集計

| 部分問題 | 条件 | 送った検索式 | 1 件以上 | 0 件 | 件数の合計 |
|---|---|---|---|---|---|
| SP-001 | 従来の方式（1 語ずつ） | 5 | 4 | 1 | 7797 |
| SP-001 | P0 | 4 | 3 | 1 | 48 |
| SP-001 | P1 | 6 | 4 | 2 | 22 |
| SP-003 | 従来の方式（1 語ずつ） | 5 | 2 | 3 | 24 |
| SP-003 | P0 | 6 | 3 | 3 | 74 |
| SP-003 | P1 | 4 | 0 | 4 | 0 |

## 2. 検索式ごとの件数と上位 3 件

| 部分問題 | 条件 | 言語 | 検索式 | 件数 | 上位 3 件のタイトル |
|---|---|---|---|---|---|
| SP-001 | 従来の方式（1 語ずつ） | ja | `時間管理` | 1534 | 時間管理の学び方に関する基礎的研究 / 親の時間管理支援に関する基礎的研究 / 時間管理研究の現在 |
| SP-001 | 従来の方式（1 語ずつ） | ja | `家事効率` | 0 | － |
| SP-001 | 従来の方式（1 語ずつ） | ja | `親子コミュニケーション` | 50 | 親子コミュニケーションの実態 / 親子コミュニケーションの実態 /  |
| SP-001 | 従来の方式（1 語ずつ） | ja | `育児支援` | 3272 |  / 特集 母子の納得をめざす母乳育児支援  防災面でも役に立つ母乳育児 / 解析《新儿童及育儿支援制度》的育儿支援动向 |
| SP-001 | 従来の方式（1 語ずつ） | ja | `生活時間` | 2941 |  /  /  |
| SP-001 | P0 | ja | `((時間管理 OR 時間配分 OR 生活時間 OR タイムマネジメント) AND (家事 OR 家事労働 OR 家事効率化 OR 家庭内タスク) AND (育児 OR 子育て OR 親子時間 OR 子どもとの時間) AND (時間制約 OR 固定予定 OR スケジューリング OR ワークライフバランス))` | 7 | 在宅勤務とワークライフバランス――コロナ禍における変化と課題―― / 乳幼児子育て中の雇用者のワークライフバランスに影響を及ぼす要因 / 生活時間を考慮した貧困分析 |
| SP-001 | P0 | en | `((time management OR time allocation OR time use OR daily routine) AND (housework OR household chores OR domestic labor OR household tasks) AND (childcare OR parenting OR parent-child time OR family time) AND (time constraints OR fixed commitments OR scheduling OR work-family balance))` | 30 | The impact of the overtime cap on working time and on time spent on housework and childcare in Japan / Reconsidering the Division of Household Labor: Incorporating Volunteer Work and Informal Support / The Intergenerational Transmission of Gender Roles: Children's Contribution to Housework in Germany |
| SP-001 | P0 | ja | `((スケジューリング OR 最適化 OR タスク割当 OR 優先順位付け OR 制約充足) AND (家事 OR 家庭内タスク OR 育児 OR 子育て) AND (時間制約 OR 固定予定 OR 限られた時間) AND (意思決定支援 OR 行動計画 OR 生活支援))` | 0 | － |
| SP-001 | P0 | en | `((scheduling OR optimization OR task allocation OR prioritization OR constraint satisfaction) AND (household tasks OR household chores OR childcare OR parenting) AND (time constraints OR fixed commitments OR limited time) AND (decision support OR action planning OR planning support))` | 11 | 1399. Parental Perceptions of the Childhood Vaccination Schedule and Combination Vaccines in the United States (US) / A Novel eDNA-Based Approach for Hybrid Detection: Implications for Conservation Management / Child Life Services |
| SP-001 | P1 | ja | `(時間管理 OR 時間配分 OR 生活時間 OR タイムユース) AND (家事 OR 家事労働 OR 家庭内労働 OR 家庭内タスク) AND (育児 OR 子育て OR 親子時間 OR 親子相互作用) AND (時間制約 OR 固定スケジュール OR 予定制約 OR ワークファミリーバランス)` | 3 | ワーク・ライフ・バランス時代における男性の家事育児時間の規定要因等に関する実証分析 / ＜翻訳＞董晓(暁)媛・安新莉著『無償労働のジェンダー・パターンと貨幣評価 : 中国初の大規模時間使用調査の結果から』 / 残業時間の要因分析 |
| SP-001 | P1 | en | `(time management OR time allocation OR time use OR time-use) AND (housework OR household chores OR domestic labor OR household tasks) AND (childcare OR parenting OR parent-child time OR parent-child interaction) AND (time constraint OR temporal constraint OR fixed schedule OR schedule constraint OR work-family balance)` | 8 | The impact of the overtime cap on working time and on time spent on housework and childcare in Japan / The Intergenerational Transmission of Gender Roles: Children's Contribution to Housework in Germany / The constraints on women's marriage, childbirth and employment, and effects of work-life balance policies : empirical analysis using Japanese household panel surveys |
| SP-001 | P1 | ja | `(スケジューリング OR タスク管理 OR 優先順位付け OR 計画支援) AND (家庭内タスク OR 家事 OR 育児) AND (最適化 OR 意思決定支援 OR 行動推薦) AND (時間制約 OR 制約条件 OR 固定予定)` | 0 | － |
| SP-001 | P1 | en | `(scheduling OR task management OR prioritization OR planning support) AND (household tasks OR housework OR childcare) AND (optimization OR decision support OR task recommendation OR behavior recommendation) AND (time constraint OR temporal constraint OR fixed appointment OR schedule constraint)` | 2 | Demonstration of a Compatibility-Based Childcare Support Service using Quantum Annealing / 生活保護ケースワーカーの業務とは何か : 週間業務日誌の分析から |
| SP-001 | P1 | ja | `(家事効率化 OR 家事時短 OR 家事支援 OR 生活支援) AND (食事準備 OR 片付け OR 掃除 OR 洗濯 OR 家庭内労働) AND (時間管理 OR 時間配分 OR ルーティン設計) AND (育児 OR 子育て OR 家庭生活)` | 0 | － |
| SP-001 | P1 | en | `(household efficiency OR housework reduction OR household support OR domestic labor saving) AND (meal preparation OR cleaning OR laundry OR household chores) AND (time management OR time allocation OR routine design) AND (childcare OR parenting OR family time OR family life)` | 9 | 生活時間構造からみた既婚看護婦の家庭経営 / Teleworking in Portuguese communities during the COVID-19 pandemic / A qualitative study exploring the dietary gatekeeper's food literacy and barriers to healthy eating in the home environment |
| SP-003 | 従来の方式（1 語ずつ） | ja | `効率的な料理` | 0 | － |
| SP-003 | 従来の方式（1 語ずつ） | ja | `時短調理` | 23 | 電子レンジを活用した時短調理 / 商品戦略 エスビー食品 : 内食志向の追い風を生かす時短調理と本格の味わいを提案 / 卸オリジナル商品 : 健康志向、時短調理などに対応したオリジナル商品が続々 |
| SP-003 | 従来の方式（1 語ずつ） | ja | `家庭料理の工夫` | 0 | － |
| SP-003 | 従来の方式（1 語ずつ） | ja | `料理の合理化` | 1 | 鶏卵料理の合理化と普及をめざして |
| SP-003 | 従来の方式（1 語ずつ） | ja | `食事準備の効率化` | 0 | － |
| SP-003 | P0 | ja | `(手作り OR 手づくり OR 自家製 OR 家庭料理) AND (時短 OR 短時間調理 OR 効率化 OR 簡便調理 OR 手間削減) AND (栄養バランス OR 栄養管理 OR 献立設計 OR バランス食)` | 0 | － |
| SP-003 | P0 | en | `(homemade OR "home cooking" OR "from scratch" OR "scratch cooking") AND ("time-saving" OR "quick cooking" OR "efficient cooking" OR convenience OR "labor-saving") AND ("nutritional balance" OR "balanced diet" OR "meal planning" OR "healthy diet")` | 1 | 日本人学生の抱くおいしい食のイメージ 大手前大学学生の事例 |
| SP-003 | P0 | ja | `(手作り感 OR 手作り志向 OR 自家製感 OR 本格感 OR 納得感 OR 満足感) AND (簡便 OR 利便性 OR 時短 OR 半調理 OR ミールキット) AND (料理 OR 食品 OR レシピ OR 家庭料理)` | 8 | 「簡便性」「手作り感」「メニュー提案」の具現化を模索する調味料市場 / 調理方法の違いが調理者の心理におよぼす影響 / アンケートと特許分析による新規ビジネスモデルの提案 |
| SP-003 | P0 | en | `("homemade feel" OR "perceived homemade" OR authenticity OR "from scratch" OR satisfaction) AND (convenience OR "time-saving" OR "semi-prepared" OR "meal kit") AND (cooking OR food OR recipe OR "home cooking")` | 65 | Aiming for better use of convenience food: an analysis based on meal production functions at home / COVID-19 as an Opportunity for a Healthy-Sustainable Food Transition. An Analysis of Dietary Transformations during the First Italian Lockdown / A Comparative Study of the User Interaction Behavior and Experience in a Home-Oriented Multi-User Interface (MUI) During Family Collaborative Cooking |
| SP-003 | P0 | ja | `(下ごしらえ OR 下処理 OR 段取り OR 作り置き OR 同時調理 OR ワンポット OR 電子レンジ調理) AND (時短 OR 工程短縮 OR 効率化 OR 省力化) AND (手作り OR 家庭料理 OR レシピ) AND (栄養 OR 栄養バランス)` | 0 | － |
| SP-003 | P0 | en | `("prep work" OR "pre-preparation" OR "batch cooking" OR "simultaneous cooking" OR "one-pot cooking" OR "microwave cooking") AND ("time-saving" OR "process simplification" OR "efficient cooking" OR "labor-saving") AND (homemade OR "home cooking" OR recipe) AND (nutrition OR "nutritional balance")` | 0 | － |
| SP-003 | P1 | ja | `(手作り OR 手作り感 OR 自家製 OR 家庭料理 OR 手料理) AND (時短調理 OR 調理時間短縮 OR 調理効率化 OR 省力化 OR 下ごしらえ OR 作り置き) AND (納得感 OR 満足感 OR 達成感 OR 自己効力感 OR 自己関与) AND (栄養バランス OR 健康的食事 OR 献立設計 OR 栄養管理)` | 0 | － |
| SP-003 | P1 | en | `(homemade OR "home cooking" OR "scratch cooking" OR "from scratch" OR "culinary authenticity") AND ("time-saving cooking" OR "cooking time reduction" OR "efficient cooking" OR "meal prep" OR "make-ahead cooking" OR "labor-saving cooking") AND (satisfaction OR "sense of accomplishment" OR "self-efficacy" OR "self-involvement" OR "perceived effort") AND ("nutritional balance" OR "healthy diet" OR "meal planning" OR "menu planning" OR "diet quality")` | 0 | － |
| SP-003 | P1 | ja | `(調理支援 OR レシピ推薦 OR 献立提案 OR スマートキッチン OR 調理家電) AND (手作り OR 手作り感 OR 家庭料理 OR 自家製) AND (時短 OR 効率化 OR 調理時間短縮 OR 省力化) AND (栄養バランス OR 健康的食事 OR 栄養管理)` | 0 | － |
| SP-003 | P1 | en | `("cooking support" OR "recipe recommendation" OR "meal planning" OR "smart kitchen" OR "cooking appliance") AND (homemade OR "home cooking" OR "scratch cooking" OR "perceived homemade quality") AND ("time-saving" OR efficiency OR "cooking time reduction" OR "labor-saving") AND ("nutritional balance" OR "healthy meal" OR "nutrition management" OR "diet quality")` | 0 | － |

## 3. 報告用: SP-001 の部分問題 → 観点 → 検索式 → 件数 → 文献タイトル（P0、run1）

- 部分問題: **SP-001 夕方の時間管理の最適化** — 平日17時から20時の時間帯における家事と子どもとの時間の配分を最適化する方法を探る。
- 観点（6 件）: 時間制約・時間配分、家事効率化、育児・親子時間、最適化・意思決定支援、ワークライフバランス・働く親、支援技術・自動化

| 部分問題 | 観点（検索式に語が含まれる観点） | 検索式（文献） | 言語 | 件数 | 上位 3 件のタイトル |
|---|---|---|---|---|---|
| SP-001 夕方の時間管理の最適化 | 時間制約・時間配分、家事効率化、育児・親子時間、ワークライフバランス・働く親 | `((時間管理 OR 時間配分 OR 生活時間 OR タイムマネジメント) AND (家事 OR 家事労働 OR 家事効率化 OR 家庭内タスク) AND (育児 OR 子育て OR 親子時間 OR 子どもとの時間) AND (時間制約 OR 固定予定 OR スケジューリング OR ワークライフバランス))` | ja | 7 | 在宅勤務とワークライフバランス――コロナ禍における変化と課題――<br>乳幼児子育て中の雇用者のワークライフバランスに影響を及ぼす要因<br>生活時間を考慮した貧困分析 |
| SP-001 夕方の時間管理の最適化 | 時間制約・時間配分、家事効率化、育児・親子時間、ワークライフバランス・働く親 | `((time management OR time allocation OR time use OR daily routine) AND (housework OR household chores OR domestic labor OR household tasks) AND (childcare OR parenting OR parent-child time OR family time) AND (time constraints OR fixed commitments OR scheduling OR work-family balance))` | en | 30 | The impact of the overtime cap on working time and on time spent on housework and childcare in Japan<br>Reconsidering the Division of Household Labor: Incorporating Volunteer Work and Informal Support<br>The Intergenerational Transmission of Gender Roles: Children's Contribution to Housework in Germany |
| SP-001 夕方の時間管理の最適化 | 時間制約・時間配分、家事効率化、育児・親子時間、最適化・意思決定支援 | `((スケジューリング OR 最適化 OR タスク割当 OR 優先順位付け OR 制約充足) AND (家事 OR 家庭内タスク OR 育児 OR 子育て) AND (時間制約 OR 固定予定 OR 限られた時間) AND (意思決定支援 OR 行動計画 OR 生活支援))` | ja | 0 | （0 件） |
| SP-001 夕方の時間管理の最適化 | 時間制約・時間配分、家事効率化、育児・親子時間、最適化・意思決定支援 | `((scheduling OR optimization OR task allocation OR prioritization OR constraint satisfaction) AND (household tasks OR household chores OR childcare OR parenting) AND (time constraints OR fixed commitments OR limited time) AND (decision support OR action planning OR planning support))` | en | 11 | 1399. Parental Perceptions of the Childhood Vaccination Schedule and Combination Vaccines in the United States (US)<br>A Novel eDNA-Based Approach for Hybrid Detection: Implications for Conservation Management<br>Child Life Services |
