# 検索語生成結果

- condition: C
- 検索語生成モデル: gpt-5.5（temperature: API既定値）
- 分割パターン: DP-002（矛盾・トレードオフ中心の分割）
- 分割結果の出どころ: data/decompositions/IR_1215_decomposition_1005.json
- 部分問題数: 2
- プロンプトに渡した項目: description, decomposition_axis, linked_ir_items, search_intent, constraints（プロンプト条件: base）

## 部分問題ごとの検索語

| 部分問題 | 日本語 | 英語 | 固有語（ja） | 固有語（en） |
|---|---|---|---|---|
| SP-003: 手作りの納得感を維持するための工夫 | 手作り料理, 時短調理, 段取り, 栄養バランス, 調理支援, 手作り, 調理時間短縮, 下ごしらえ, バランス食, 献立支援, 自炊, 効率化, 作り置き, 栄養管理, レシピ推薦, 家庭料理, 簡便調理, ミールプレップ, 食事設計, 調理器具, ホームメイド, 省力化, 同時調理, 献立計画, キッチン家電, 手料理, 短時間調理, ワンポット調理, 健康的な食事, 調理装置, 食材準備 | homemade cooking, time-saving cooking, mise en place, nutritional balance, cooking support, home cooking, reduced cooking time, advance preparation, balanced diet, meal planning support, scratch cooking, cooking efficiency, meal prep, nutrition management, recipe recommendation, from-scratch cooking, quick preparation, batch preparation, meal planning, cooking utensil, home-prepared meals, labor-saving cooking, parallel cooking, healthy meals, kitchen appliance, simple cooking, one-pot cooking, dietary quality, cooking device, ingredient preparation | 25/31 | 27/30 |
| SP-004: 外食や総菜利用に対する心理的障壁 | 外食, 心理的抵抗, 手作り感, 受容, 安心, 半調理, 中食, 抵抗感, 手作り, 利用意向, 安全, 仕上げ調理, 総菜, 罪悪感, 家庭料理, 購買意図, 健康志向, 簡便調理, 惣菜, ためらい, 自炊, 態度変容, 栄養バランス, レシピ提案, デリカ, 後ろめたさ, 内食, ナッジ, 品質知覚, 調理支援, 調理済み食品, 消費者不安, 料理への関与, フレーミング, 原材料表示, 個別化, テイクアウト, 認知的不協和, 真正性, 情報提示, トレーサビリティ, パーソナライズ, 宅配食, 心理的リアクタンス, 本物感, ストーリーテリング, 透明性, 体験設計, ミールキット, アンビバレンス, 納得感, カスタマイゼーション | eating out, psychological resistance, homemade, acceptance, trust, semi-prepared food, dining out, reluctance, home cooking, adoption, safety, finishing cooking, prepared meals, guilt, home-cooked meal, usage intention, health consciousness, convenience cooking, ready-to-eat meals, consumer guilt, cooking involvement, purchase intention, nutritional balance, recipe recommendation, ready meals, hesitation, consumer involvement, attitude change, perceived quality, cooking assistance, deli foods, consumer anxiety, authenticity, nudge, ingredient labeling, personalization, takeout, cognitive dissonance, perceived authenticity, framing, traceability, customized meal, takeaway, psychological reactance, perceived homemade, information disclosure, transparency, experience design, meal delivery, ambivalence, self-preparation, storytelling, meal kit, customization | 46/52 | 51/54 |

固有語: 他の部分問題の検索語に出てこない語の数 / その部分問題の語数

### SP-003: 手作りの納得感を維持するための工夫

- 検索意図: 手作り料理の工夫や時短レシピに関する情報を探す。
- 制約条件（具体的な値はフィルタリング用に保持）: 栄養バランスを重視, 手作りにこだわる
- 生成モード: `llm`

#### 観点別の検索語（5 観点）

| 観点 | 日本語 | 英語 |
|---|---|---|
| 手作り・家庭調理の志向 | 手作り料理, 手作り, 自炊, 家庭料理, ホームメイド, 手料理 | homemade cooking, home cooking, scratch cooking, from-scratch cooking, home-prepared meals |
| 効率化・時短 | 時短調理, 調理時間短縮, 効率化, 簡便調理, 省力化, 短時間調理 | time-saving cooking, reduced cooking time, cooking efficiency, quick preparation, labor-saving cooking, simple cooking |
| 調理プロセスの工夫 | 段取り, 下ごしらえ, 作り置き, ミールプレップ, 同時調理, ワンポット調理, 食材準備 | mise en place, advance preparation, meal prep, batch preparation, parallel cooking, one-pot cooking, ingredient preparation |
| 栄養バランス・献立設計 | 栄養バランス, バランス食, 栄養管理, 食事設計, 献立計画, 健康的な食事 | nutritional balance, balanced diet, nutrition management, meal planning, healthy meals, dietary quality |
| 調理支援・道具・システム | 調理支援, 献立支援, レシピ推薦, 調理器具, キッチン家電, 調理装置 | cooking support, meal planning support, recipe recommendation, cooking utensil, kitchen appliance, cooking device |

#### 検索式（8 本。保存のみで検索には未使用）

| 対象 | 言語 | 検索の方向 | 検索式 | 狙い |
|---|---|---|---|---|
| 文献 | ja | 家政学・栄養学・食生活研究の方向から探す | `(手作り料理 OR 自炊 OR 家庭料理 OR ホームメイド OR 手料理) AND (時短調理 OR 調理時間短縮 OR 効率化 OR 簡便調理 OR 短時間調理) AND (栄養バランス OR バランス食 OR 献立計画 OR 食事設計 OR 健康的な食事)` | 手作り志向を保ちながら短時間で栄養バランスのよい食事を作る方法や実践例を見つける |
| 文献 | en | home economics, nutrition, and dietary behavior research | `(homemade cooking OR home cooking OR scratch cooking OR from-scratch cooking OR home-prepared meals) AND (time-saving cooking OR reduced cooking time OR cooking efficiency OR quick preparation OR simple cooking) AND (nutritional balance OR balanced diet OR meal planning OR dietary quality OR healthy meals)` | Find studies on nutritionally balanced, time-saving methods for homemade or home-prepared meals |
| 文献 | ja | 調理科学・作業分析・調理工程改善の方向から探す | `(家庭料理 OR 自炊 OR 手作り料理) AND (段取り OR 下ごしらえ OR 作り置き OR ミールプレップ OR 同時調理 OR ワンポット調理) AND (効率化 OR 時短調理 OR 調理時間短縮 OR 省力化) AND (栄養バランス OR 栄養管理 OR 食事設計)` | 調理工程、下ごしらえ、同時調理などによって手作り料理を効率化する具体的な工夫を見つける |
| 文献 | en | cooking science, workflow optimization, and food preparation research | `(home cooking OR homemade cooking OR scratch cooking) AND (mise en place OR advance preparation OR meal prep OR batch preparation OR parallel cooking OR one-pot cooking) AND (cooking efficiency OR time-saving cooking OR reduced cooking time OR labor-saving cooking) AND (nutritional balance OR nutrition management OR meal planning)` | Find workflow and preparation strategies that improve efficiency while preserving homemade cooking and nutritional quality |
| 特許 | ja | 調理器具・キッチン家電・調理支援システムの技術分野から探す | `(手作り OR 自炊 OR 家庭料理 OR 手料理) AND (調理支援 OR 献立支援 OR レシピ推薦 OR 調理器具 OR キッチン家電 OR 調理装置) AND (時短 OR 省力化 OR 効率化 OR 簡便) AND (栄養バランス OR 栄養管理 OR 献立計画)` | 手作り調理を支援し、時短と栄養管理を両立する装置・システム・ソフトウェア技術を見つける |
| 特許 | en | kitchen appliances, cooking devices, and cooking assistance systems | `(homemade OR home cooking OR home-prepared OR scratch cooking) AND (cooking support OR meal planning support OR recipe recommendation OR kitchen appliance OR cooking device OR cooking system) AND (time-saving OR labor-saving OR efficiency OR simple) AND (nutritional balance OR nutrition management OR meal planning)` | Find patented devices or systems that support efficient homemade cooking with nutritional balance |
| 特許 | ja | 食材準備・保存容器・加熱方法・調理方法の技術分野から探す | `(下ごしらえ OR 作り置き OR ミールプレップ OR 食材準備) AND (保存 OR 加熱 OR 調理方法 OR 容器 OR 包装) AND (時短 OR 簡便 OR 省力 OR 効率化) AND (栄養 OR 栄養保持 OR 品質保持)` | 事前準備や保存、加熱方法によって手作り料理の負担を減らし、栄養や品質を保つ技術を見つける |
| 特許 | en | ingredient preparation, storage containers, heating methods, and cooking processes | `(advance preparation OR meal prep OR ingredient preparation OR batch preparation) AND (storage OR heating OR cooking method OR container OR packaging) AND (time-saving OR simple OR labor-saving OR efficiency) AND (nutrition OR nutrient retention OR quality retention)` | Find technologies for preparation, storage, and cooking processes that reduce effort while maintaining nutrition and handmade quality |

#### 関連語

- 日本語: 半調理, プレクック, 冷凍ストック, 常備菜, 一汁三菜, 家庭内食事管理, 食行動, 調理負担, 調理スキル, 食品ロス削減, 買い物計画, 食材使い回し, レシピ最適化, パーソナライズ献立, スマートキッチン, IoT調理, 栄養素保持, 鮮度保持, 味の再現性, 手間削減
- 英語: semi-prepared food, pre-cooked ingredients, freezer meals, make-ahead meals, home meal management, dietary behavior, cooking burden, cooking skills, food waste reduction, grocery planning, ingredient reuse, recipe optimization, personalized meal planning, smart kitchen, IoT cooking, nutrient preservation, freshness retention, taste consistency, effort reduction

### SP-004: 外食や総菜利用に対する心理的障壁

- 検索意図: 外食や総菜の利用に関する心理的要因や改善策について調査する。
- 制約条件（具体的な値はフィルタリング用に保持）: 外食を避けたい価値観, 手作りの納得感を保持
- 生成モード: `llm`

#### 観点別の検索語（6 観点）

| 観点 | 日本語 | 英語 |
|---|---|---|
| 利用対象・食事形態 | 外食, 中食, 総菜, 惣菜, デリカ, 調理済み食品, テイクアウト, 宅配食, ミールキット | eating out, dining out, prepared meals, ready-to-eat meals, ready meals, deli foods, takeout, takeaway, meal delivery, meal kit |
| 心理的抵抗・葛藤 | 心理的抵抗, 抵抗感, 罪悪感, ためらい, 後ろめたさ, 消費者不安, 認知的不協和, 心理的リアクタンス, アンビバレンス | psychological resistance, reluctance, guilt, consumer guilt, hesitation, consumer anxiety, cognitive dissonance, psychological reactance, ambivalence |
| 価値観・手作りの納得感 | 手作り感, 手作り, 家庭料理, 自炊, 内食, 料理への関与, 真正性, 本物感, 納得感 | homemade, home cooking, home-cooked meal, cooking involvement, consumer involvement, authenticity, perceived authenticity, perceived homemade, self-preparation |
| 受容促進・心理的介入 | 受容, 利用意向, 購買意図, 態度変容, ナッジ, フレーミング, 情報提示, ストーリーテリング, カスタマイゼーション | acceptance, adoption, usage intention, purchase intention, attitude change, nudge, framing, information disclosure, storytelling, customization |
| 安心・健康・品質価値 | 安心, 安全, 健康志向, 栄養バランス, 品質知覚, 原材料表示, トレーサビリティ, 透明性 | trust, safety, health consciousness, nutritional balance, perceived quality, ingredient labeling, traceability, transparency |
| 製品・サービス設計 | 半調理, 仕上げ調理, 簡便調理, レシピ提案, 調理支援, 個別化, パーソナライズ, 体験設計 | semi-prepared food, finishing cooking, convenience cooking, recipe recommendation, cooking assistance, personalization, customized meal, experience design |

#### 検索式（12 本。保存のみで検索には未使用）

| 対象 | 言語 | 検索の方向 | 検索式 | 狙い |
|---|---|---|---|---|
| 文献 | ja | 消費者心理・マーケティング研究の方向 | `(外食 OR 中食 OR 総菜 OR 惣菜 OR 調理済み食品 OR テイクアウト OR 宅配食) AND (心理的抵抗 OR 抵抗感 OR 罪悪感 OR ためらい OR 後ろめたさ OR 認知的不協和 OR アンビバレンス) AND (受容 OR 利用意向 OR 購買意図 OR 態度変容 OR ナッジ OR フレーミング)` | 外食や総菜利用に対する抵抗感・罪悪感の要因と、それを和らげる心理的介入を見つける。 |
| 文献 | ja | 食文化・家庭料理・家事研究の方向 | `(中食 OR 総菜 OR 惣菜 OR 調理済み食品 OR ミールキット) AND (手作り感 OR 手作り OR 家庭料理 OR 自炊 OR 内食 OR 料理への関与) AND (納得感 OR 真正性 OR 本物感 OR 受容 OR 満足)` | 手作りの納得感や家庭料理らしさを保ちながら外部調理食品を利用するための要因を見つける。 |
| 文献 | ja | 健康行動・食品情報表示研究の方向 | `(外食 OR 中食 OR 総菜 OR 惣菜 OR 調理済み食品 OR 宅配食) AND (安心 OR 安全 OR 健康志向 OR 栄養バランス OR 品質知覚) AND (情報提示 OR 原材料表示 OR トレーサビリティ OR 透明性) AND (利用意向 OR 購買意図 OR 受容)` | 健康・安全・品質に関する情報提示が心理的抵抗を低減し利用受容を高めるかを調べる。 |
| 文献 | en | consumer psychology and food marketing | `(eating out OR dining out OR prepared meals OR ready-to-eat meals OR ready meals OR takeout OR takeaway OR meal delivery) AND (psychological resistance OR reluctance OR consumer guilt OR guilt OR cognitive dissonance OR ambivalence OR consumer anxiety) AND (acceptance OR adoption OR usage intention OR purchase intention OR attitude change OR nudge OR framing)` | Find studies on psychological barriers, guilt, and interventions that increase acceptance of eating out or prepared meals. |
| 文献 | en | home cooking, food culture, and meal practice studies | `(prepared meals OR ready meals OR deli foods OR meal kit OR takeout OR meal delivery) AND (homemade OR home cooking OR home-cooked meal OR cooking involvement OR self-preparation OR perceived homemade) AND (authenticity OR perceived authenticity OR acceptance OR satisfaction)` | Find research on preserving a sense of homemade authenticity or involvement when using externally prepared food. |
| 文献 | en | health communication and food labeling research | `(prepared meals OR ready-to-eat meals OR dining out OR takeout OR meal delivery) AND (trust OR safety OR health consciousness OR nutritional balance OR perceived quality) AND (information disclosure OR ingredient labeling OR traceability OR transparency) AND (acceptance OR usage intention OR purchase intention)` | Find evidence on whether transparency, labeling, and quality information reduce concerns and improve adoption. |
| 特許 | ja | 食品・ミールキット・調理支援技術の方向 | `(総菜 OR 惣菜 OR 調理済み食品 OR 半調理 OR ミールキット OR 宅配食) AND (手作り感 OR 家庭料理 OR 仕上げ調理 OR 簡便調理 OR 料理への関与) AND (レシピ提案 OR 調理支援 OR 個別化 OR パーソナライズ OR カスタマイゼーション)` | 利用者が一部調理に関与でき、手作り感や納得感を得やすい食品・サービス技術を見つける。 |
| 特許 | ja | 食品表示・情報提示・購買支援システムの方向 | `(外食 OR 中食 OR 総菜 OR 惣菜 OR 調理済み食品 OR テイクアウト OR 宅配食) AND (安心 OR 安全 OR 健康志向 OR 栄養バランス OR 品質知覚 OR トレーサビリティ) AND (情報提示 OR 原材料表示 OR 透明性 OR 推薦 OR 購買支援)` | 原材料・栄養・由来などの情報提示により不安や抵抗感を軽減する表示・推薦・購買支援技術を見つける。 |
| 特許 | ja | 外食・中食サービスの体験設計の方向 | `(外食 OR 中食 OR テイクアウト OR 宅配食 OR 調理済み食品) AND (利用意向 OR 購買意図 OR 満足 OR 受容 OR 態度変容) AND (ナッジ OR フレーミング OR ストーリーテリング OR 体験設計 OR パーソナライズ)` | 心理的な抵抗を下げ、外食・中食利用を肯定しやすくするサービス設計やUI技術を見つける。 |
| 特許 | en | food products, meal kits, and cooking assistance technologies | `(prepared meals OR ready-to-eat meals OR ready meals OR semi-prepared food OR meal kit OR meal delivery) AND (homemade OR home cooking OR finishing cooking OR convenience cooking OR cooking involvement OR perceived homemade) AND (recipe recommendation OR cooking assistance OR personalization OR customized meal OR customization)` | Find technologies that let users participate in final cooking or customization to preserve a homemade feeling. |
| 特許 | en | food information display and purchase support systems | `(dining out OR prepared meals OR ready-to-eat meals OR takeout OR takeaway OR meal delivery) AND (trust OR safety OR health consciousness OR nutritional balance OR perceived quality OR traceability) AND (information disclosure OR ingredient labeling OR transparency OR recommendation OR purchase support)` | Find information presentation, labeling, traceability, or recommendation systems that reduce concern and support acceptance. |
| 特許 | en | restaurant, takeout, and prepared-meal service experience design | `(eating out OR dining out OR takeout OR takeaway OR meal delivery OR prepared meals) AND (acceptance OR adoption OR usage intention OR purchase intention OR satisfaction OR attitude change) AND (nudge OR framing OR storytelling OR experience design OR personalization)` | Find service or interface designs that make use of eating out or prepared meals feel more acceptable and value-consistent. |

#### 関連語

- 日本語: 家事負担感, 時短志向, 便利さの正当化, 良い母親規範, 食卓規範, 食育, 内食回帰, 共食, 家族への配慮, 料理アイデンティティ, セルフライセンシング, 道徳的消費, 生活満足, ウェルビーイング, 感情価値, プロセス価値, 参加型消費, 共同創造, 罪悪感マーケティング, ヘルシーメニュー
- 英語: domestic labor burden, time-saving orientation, convenience justification, good mother norm, food norms, family care, commensality, cooking identity, self-licensing, moral consumption, emotional value, process value, participatory consumption, co-creation, well-being, meal planning, food choice motives, convenience food, healthy menu, value congruence

## 後続工程へ渡す検索語（downstream_keywords）

後続工程（文献検索・アイデアの種抽出・企画案生成）に渡した検索語。条件 C では ir_keywords は使わず空になる。subproblem_keywords の各部分問題のja / en を，部分問題をまたいで 1 語ずつ交互に並べたもの（CiNii 検索は先頭から --cinii-queries 語だけを使うため）。

- 日本語: 手作り料理, 外食, 時短調理, 心理的抵抗, 段取り, 手作り感, 栄養バランス, 受容, 調理支援, 安心, 手作り, 半調理, 調理時間短縮, 中食, 下ごしらえ, 抵抗感, バランス食, 献立支援, 利用意向, 自炊, 安全, 効率化, 仕上げ調理, 作り置き, 総菜, 栄養管理, 罪悪感, レシピ推薦, 家庭料理, 購買意図, 簡便調理, 健康志向, ミールプレップ, 食事設計, 惣菜, 調理器具, ためらい, ホームメイド, 省力化, 態度変容, 同時調理, 献立計画, レシピ提案, キッチン家電, デリカ, 手料理, 後ろめたさ, 短時間調理, 内食, ワンポット調理, ナッジ, 健康的な食事, 品質知覚, 調理装置, 食材準備, 調理済み食品, 消費者不安, 料理への関与, フレーミング, 原材料表示, 個別化, テイクアウト, 認知的不協和, 真正性, 情報提示, トレーサビリティ, パーソナライズ, 宅配食, 心理的リアクタンス, 本物感, ストーリーテリング, 透明性, 体験設計, ミールキット, アンビバレンス, 納得感, カスタマイゼーション
- 英語: homemade cooking, eating out, time-saving cooking, psychological resistance, mise en place, homemade, nutritional balance, acceptance, cooking support, trust, home cooking, semi-prepared food, reduced cooking time, dining out, advance preparation, reluctance, balanced diet, meal planning support, adoption, scratch cooking, safety, cooking efficiency, finishing cooking, meal prep, prepared meals, nutrition management, guilt, recipe recommendation, home-cooked meal, from-scratch cooking, usage intention, quick preparation, health consciousness, batch preparation, convenience cooking, meal planning, ready-to-eat meals, cooking utensil, consumer guilt, home-prepared meals, cooking involvement, labor-saving cooking, purchase intention, parallel cooking, healthy meals, kitchen appliance, ready meals, simple cooking, hesitation, one-pot cooking, consumer involvement, dietary quality, attitude change, cooking device, perceived quality, ingredient preparation, cooking assistance, deli foods, consumer anxiety, authenticity, nudge, ingredient labeling, personalization, takeout, cognitive dissonance, perceived authenticity, framing, traceability, customized meal, takeaway, psychological reactance, perceived homemade, information disclosure, transparency, experience design, meal delivery, ambivalence, self-preparation, storytelling, meal kit, customization
