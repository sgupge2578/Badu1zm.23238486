# 「納得感」が検索語に出ない原因の確認（2026-10-08）

指導教員の指摘「生成AIが使い方を間違えている、または重要でないものを重視しているのではないか。プロンプトを工夫すべきではないか」を確かめた。
実験の前に、計画（`PLAN.md`）と中心概念・判定用の正規表現（`central_concepts.json`）をコミットした（`4b33030`）。

- **仮説①（分割の段階の問題）:** 問題分割が「納得感」を部分問題の中心に置かない、または name にしか書かないため、後段が拾えない。
- **仮説②（検索語生成の段階の問題）:** 入力に「納得感」があっても、検索語生成の LLM が重視しない、または誤って解釈する。

## 結論

**仮説①が支持され、仮説②は支持されなかった。**

- 前回 SP-003 で「納得感」が出なかった直接の原因は、検索語生成に name を渡していなかったことにある。「納得感」は、固定の分割結果の SP-003 では name にしか書かれていなかった。name を加えただけの P0 では、5 回すべてで中心概念が検索語に出た（name なしの base では 3 回中 1 回）。
- LLM による中心概念の解釈は、IR とほぼ一致していた（P1・P2 の 60 件中 58 件が「合っている」、2 件が「一部合っている」、「合っていない」は 0 件）。使い方を間違えている、または重要でないものを重視している、という様子は見られなかった。
- 問題分割を 5 回実行すると、「納得感」が部分問題の中心（name・description・search_intent のいずれか）に出たのは 3 回で、name に出たのは 2 回だけだった。残りは、1 回が制約条件の中だけ、1 回はまったく出なかった。部分問題への出現 11 件で見ると、7 件は制約条件の中だけだった。この概念が後段に届くかどうかは、分割の結果と、分割から検索語生成へ渡す項目に左右される。
- プロンプトの工夫（P1・P2）で、中心概念の出現は増えなかった（P0 で上限に達している）。P2 は、IR の具体的な記述に基づく解釈を出せた（SP-003 で 5/5。P1 は 0/5）。その一方で、はみ出しが 21% に増え、語数も増えた。
- 文献の取得では、中心概念を AND の必須の語群として足した検索式が 0 件になった（P1 の SP-003、4 本すべて）。中心概念を OR の選択肢に含めた P0 の検索式では、関連する文献が取れた。

## 実験1：分割の段階

### 1. IR の中の「納得感」（`ir_context.md`）

「納得感」とその言い換えは、IR の中心的な項目に 5 か所書かれている。

| 項目 | 記述（抜粋） |
|---|---|
| contradiction | 手作り・栄養への**納得感**を守りたい一方、仕事後の限られた時間で…家事を減らすと**納得度**が下がり… |
| contradiction_root_explanation[0] | **納得感**のある夕食の条件として、自分の調味で仕上げる・主食主菜副菜＋汁物・野菜量確保など“手作り実感”と栄養バランスへの強いこだわり… |
| objective | …栄養と**納得感**のある食事づくりと必要最小限の片付けを無理なく終えられる状態 |
| value_root_explanation[0] | …味の**納得感**と洗い物の少なさで“気持ちに余裕”が残る |
| background | …休息と**納得**の両立が崩れがち |

IR の「納得感」は、矛盾（contradiction）と目的（objective）の核にある。中身は「自分の調味で仕上げる・主食主菜副菜＋汁物・野菜量」という具体的な条件で定義されている。
関連して、罪悪感（value・problem の根拠）や「手作り実感を残す範囲に限定した外部活用」（contradiction_root_explanation[4]）も書かれている。
**重要でない概念ではない。**

### 2. 問題分割を 5 回（`decomposition_results.md`）

モデルは gpt-4o-mini（OPENAI_MODEL）。固定の分割結果は上書きしていない。

| 実行 | 部分問題数 | 「納得感」（言い換え含む）が出た部分問題 | 部分問題の中心（name・description・search_intent）になった |
|---|---|---|---|
| run1 | 7 | 2 | 1（「手作りに対する納得感の要素」） |
| run2 | 7 | 0 | 0 |
| run3 | 6 | 4 | 0（4 件とも制約条件の中だけ） |
| run4 | 6 | 2 | 1（「手作り感と時間のトレードオフ」） |
| run5 | 9 | 3 | 2（description・search_intent に「納得」。name は「手作り食へのこだわり」「外食・総菜の選択肢」） |
| 固定の分割結果 | 6 | 2 | 1（SP-003。ただし **name だけ**） |

分割は「納得感」を含む部分問題を作ることもあるが、安定しない。name に入ったのは 5 回中 2 回で、部分問題への出現 11 件のうち 7 件は制約条件（「手作りの納得感を保持」など）の中だけだった。
制約条件に置かれた概念は、検索語生成では「抽象化してよい条件」として扱われ、部分問題の中心にはならない。

## 実験2：検索語生成のプロンプト比較

検索語生成は gpt-5.5（temperature は API の既定値）。入力は固定の分割結果の 6 部分問題。各条件 5 回。
base は参考で、前回（`../faceted_keywords/`）の gpt-5.5、name なし、各 3 回。

| 条件 | 内容 |
|---|---|
| base | 依頼文 ＋ 部分問題の項目（name なし） |
| P0 | base ＋ name（「問題名」） |
| P1 | P0 ＋ 中心概念を特定し、解釈と学術的な言い換えを出力してから検索語を作る指示 |
| P2 | 2 段階。1 回目で中心概念・重要度・根拠（linked_ir_items の IR 本文との対応）を出力し、2 回目でそれを入力に検索語を作る |

プロンプトに「納得感」やその言い換えの例は入れていない（「納得感」は SP-003 の name として入力に入るだけ）。

### 結果（詳細は `results.md`）

| 指標 | base | P0 | P1 | P2 |
|---|---|---|---|---|
| 中心概念が検索語に出た割合（6 部分問題の平均） | 89% | 100% | 100% | 100% |
| 同・SP-003 | **1/3** | **5/5** | **5/5** | **5/5** |
| SP-003 で中心概念を含む観点の数（平均） | 0.3 | 1.6 | 2.0 | 2.4 |
| 中心概念の解釈が IR と合っている | － | － | 28/30（一部 2） | 30/30 |
| SP-003 の解釈が IR の具体的な条件（自分の調味・主食主菜副菜・野菜量）に触れた | － | － | 0/5 | 5/5 |
| はみ出しの割合（B/C/D） | 11%（2/4/5） | **10%**（2/4/4） | 12%（3/5/4） | **21%**（6/7/7） |
| 1 部分問題あたりの検索語（ja+en、6 部分問題の平均） | 89 | 97 | 101 | 129 |
| 観点数（平均） | 5.9 | 6.1 | 5.8 | 6.5 |

- 中心概念の判定は、事前に決めた正規表現による（言い換えを含む）。P0〜P2 はすべての部分問題で上限（5/5）に達したため、この指標では 3 条件を区別できない。
- P1 の「一部合っている」2 件は、IR に無い要因（「節約」「家事分担への不公平感」）を主要な要因に挙げたもの。
- P2 は 1 回目に IR 本文を渡すため、解釈が IR の記述に沿う。その一方で、検索語に IR の他の側面が入り込みやすい。はみ出しは、とくに SP-004〜006 で D（どの部分問題にも当たらない語）が増えた。

### はみ出しの判定

`../faceted_keywords/README.md` の判定基準（上位概念のルールと、ルール 1〜3）をそのまま使った。
`../faceted_keywords/annotations.csv` にある語はその判定を使い、新しく出た 2795 組はすべて読んで判定した。範囲外の語だけを理由ごとに `build_annotations.py` に書き、範囲外は 614 組だった。
判定は Claude が 1 人で付けた。主な線引きは次のとおり。
- SP-003 の「総菜・中食・冷凍食品」は B（SP-004）。「半調理・ミールキット」は手作りを残す工夫として A。
- SP-004 の「健康不安・添加物不安」は心理的要因として A。「塩分・油っぽさ」などの属性は D。

### 最も良かった条件の選び方と実験3の対象

事前に決めた基準（6 部分問題の平均で中心概念が検索語に出た割合 → 差が 5 ポイント以内なら SP-003 の割合 → それも同じならはみ出しの少なさ）では、**P0** が選ばれた（割合は 3 条件とも 100%、はみ出しが最少）。
P0 は比較の基準でもあるため、同じ基準で次点の **P1** も実験3の対象に加えた。**P1 の追加は事前登録に無い変更**である。

## 実験3：取得できる文献（`cinii_results.md`）

各条件の run1 の、対象が「文献」の検索式を CiNii に送った（lang=ja、sortorder=4＝関連度順、count=3、間隔 3.5 秒以上）。
従来の方式は、`../keyword_scope_check/` の run1 の日本語検索語を 1 語ずつ送った。リクエストは計 30 件。

| 部分問題 | 条件 | 送った数 | 1 件以上 | 件数の合計 | 傾向 |
|---|---|---|---|---|---|
| SP-001 | 従来の方式 | 5 | 4 | 7797 | 「育児支援」3272 件、「生活時間」2941 件など広すぎる。「家事効率」は 0 件 |
| SP-001 | P0 | 4 | 3 | 48 | 絞り込めているが、英語の検索式に無関係な文献が混じる（下記） |
| SP-001 | P1 | 6 | 4 | 22 | 同上 |
| SP-003 | 従来の方式 | 5 | 2 | 24 | 「時短調理」23 件以外はほぼ 0 件 |
| SP-003 | P0 | 6 | 3 | 74 | 中心概念を OR に含めた検索式で関連文献が取れた |
| SP-003 | P1 | 4 | **0** | 0 | 中心概念を 4 つ目の AND の語群にしたため、すべて 0 件 |

- **P0 の SP-003 で関連文献が取れた例:**
  - `(手作り感 OR 手作り志向 OR … OR 納得感 OR 満足感) AND (簡便 OR … ) AND (料理 OR …)` → 8 件。「「簡便性」「手作り感」「メニュー提案」の具現化を模索する調味料市場」「調理方法の違いが調理者の心理におよぼす影響」など。
  - 英語版 → 65 件。"Aiming for better use of convenience food: an analysis based on meal production functions at home" など。
- **AND の語群が多いと 0 件になる。** AND で 3〜4 つの語群をつないだ検索式は、多くが 0 件だった。
- **英語の語句を引用符で囲まないと、意図しない文献が取れる。** `time management OR time allocation` のように複数語の語句を引用符で囲んでいない検索式は、空白が AND として解釈され、意図と違う組み合わせになる。実際に、SP-001 の英語の検索式でワクチンや環境 DNA の文献が上位に出た。引用符で囲んだ検索式（SP-003 の P0）では、この問題は起きていない。

### 報告用：SP-001 の部分問題 → 観点 → 検索式 → 件数 → 文献タイトル（P0、run1）

- 部分問題: **SP-001 夕方の時間管理の最適化** — 平日17時から20時の時間帯における家事と子どもとの時間の配分を最適化する方法を探る。
- 観点（6 件）: 時間制約・時間配分、家事効率化、育児・親子時間、最適化・意思決定支援、ワークライフバランス・働く親、支援技術・自動化
- 検索式に対応する観点は、観点別の検索語が検索式に含まれるかで判定した。

| 観点（検索式に語が含まれる観点） | 検索式（文献） | 言語 | 件数 | 上位 3 件のタイトル |
|---|---|---|---|---|
| 時間制約・時間配分、家事効率化、育児・親子時間、ワークライフバランス・働く親 | `((時間管理 OR 時間配分 OR 生活時間 OR タイムマネジメント) AND (家事 OR 家事労働 OR 家事効率化 OR 家庭内タスク) AND (育児 OR 子育て OR 親子時間 OR 子どもとの時間) AND (時間制約 OR 固定予定 OR スケジューリング OR ワークライフバランス))` | ja | 7 | 在宅勤務とワークライフバランス――コロナ禍における変化と課題――<br>乳幼児子育て中の雇用者のワークライフバランスに影響を及ぼす要因<br>生活時間を考慮した貧困分析 |
| 時間制約・時間配分、家事効率化、育児・親子時間、ワークライフバランス・働く親 | `((time management OR time allocation OR time use OR daily routine) AND (housework OR household chores OR domestic labor OR household tasks) AND (childcare OR parenting OR parent-child time OR family time) AND (time constraints OR fixed commitments OR scheduling OR work-family balance))` | en | 30 | The impact of the overtime cap on working time and on time spent on housework and childcare in Japan<br>Reconsidering the Division of Household Labor: Incorporating Volunteer Work and Informal Support<br>The Intergenerational Transmission of Gender Roles: Children's Contribution to Housework in Germany |
| 時間制約・時間配分、家事効率化、育児・親子時間、最適化・意思決定支援 | `((スケジューリング OR 最適化 OR タスク割当 OR 優先順位付け OR 制約充足) AND (家事 OR 家庭内タスク OR 育児 OR 子育て) AND (時間制約 OR 固定予定 OR 限られた時間) AND (意思決定支援 OR 行動計画 OR 生活支援))` | ja | 0 | （0 件） |
| 時間制約・時間配分、家事効率化、育児・親子時間、最適化・意思決定支援 | `((scheduling OR optimization OR task allocation OR prioritization OR constraint satisfaction) AND (household tasks OR household chores OR childcare OR parenting) AND (time constraints OR fixed commitments OR limited time) AND (decision support OR action planning OR planning support))` | en | 11 | 1399. Parental Perceptions of the Childhood Vaccination Schedule and Combination Vaccines in the United States (US)<br>A Novel eDNA-Based Approach for Hybrid Detection: Implications for Conservation Management<br>Child Life Services |

観点「支援技術・自動化」は、文献向けの検索式には使われていなかった（特許向けの検索式でだけ使われていた）。

## 考察

1. **指摘の前半（使い方の誤り・重要でないものの重視）は、検索語生成の段階では確認されなかった。** 名前を入力に含めれば、プロンプトを工夫しなくても中心概念は検索語に出た。解釈も IR と合っていた。前回の結果は、検索語生成に渡す項目（name を除いた）という、こちらの設計による部分が大きい。
2. **問題は分割の段階と、分割から検索語生成への受け渡しにある。** IR では矛盾と目的の核にある「納得感」が、分割では制約条件に回されることが多い（name に入ったのは 5 回中 2 回、部分問題への出現 11 件のうち 7 件は制約条件の中だけ）。対策の候補は次の 2 つ。
   - (a) 検索語生成の入力に name を必ず含める（P0）。
   - (b) 問題分割のプロンプトで、IR の矛盾・目的の核となる語を、部分問題の description や search_intent に書かせる。
   (b) の効果は未確認である。
3. **プロンプトの工夫（P1・P2）の効果は限定的で、副作用がある。** P2 は IR に基づく解釈と根拠を残せるので、トレーサビリティの面では価値がある（研究方針 1）。一方で、はみ出しが 2 倍になり（10% → 21%）、語数も増えた。P1 は中心概念を検索式の必須条件にしやすく、文献が 0 件になった。
4. **検索の段階では、検索式の組み方が結果を大きく左右する。** 次の 3 点を、作業3（部分問題ごとの検索）の前に決める必要がある。
   - AND でつなぐ語群の数を 2 つ程度に抑える
   - 英語の複数語の語句は引用符で囲む
   - 中心概念は AND の必須条件にするか、OR の選択肢に含めるか

## 限界

- IR は 1 件、検索語生成の入力は固定の分割結果 1 つだけである。
- 中心概念の判定は正規表現による。P0〜P2 では上限に達し、条件の差を測れなかった。
- はみ出しと解釈の判定は Claude が 1 人で付けた（理由は `build_annotations.py` と `interpretations.csv`）。
- 実験3は各条件の run1 だけで、CiNii の件数は 2026-10-08 時点のもの。P1 の追加は事前登録外である。
- gpt-5.5 は temperature を既定値（1）でしか使えない。base は前回の実行（3 回）を参考に使った。

## ファイル

| ファイル | 内容 |
|---|---|
| `PLAN.md`, `central_concepts.json` | 事前登録（計画、中心概念、判定用の正規表現） |
| `ir_extract.py` → `ir_context.md` | 実験1-1：IR の中の「納得感」 |
| `runs_decomposition/`, `decomp_check.py` → `decomposition_results.md` | 実験1-2：問題分割 5 回 |
| `runs/P0〜P2/` | 実験2：keyword_plan.json の複製（各条件 15 実行 = 6 部分問題 × 5 回） |
| `build_annotations.py` → `annotations.csv` | はみ出しの判定（新しく出た語） |
| `build_interpretations.py` → `interpretations.csv` | 中心概念の解釈の判定 |
| `analyze.py` → `results.md` | 実験2の集計 |
| `cinii_check.py` → `cinii_results.json`, `cinii_cache/` | 実験3：CiNii への送信（キャッシュ付き） |
| `cinii_report.py` → `cinii_results.md` | 実験3の表と、報告用の SP-001 の表 |

```bash
# divergence_module/ から（実験2の実行は V = P0 / P1 / P2、P = DP-001〜003、N = 1〜5）
python experiments/central_concept_check/ir_extract.py
python src/main.py --stop-after decomposition --out-dir outputs/decomp_check/run$N
python experiments/central_concept_check/decomp_check.py
python src/main.py --decomposition-json data/decompositions/IR_1215_decomposition_1005.json \
  --pattern-id $P --keyword-prompt $V --stop-after keywords --out-dir outputs/prompt_compare/$V/${P}_run$N
python experiments/central_concept_check/build_interpretations.py
python experiments/central_concept_check/analyze.py
python experiments/central_concept_check/cinii_check.py old P0 P1
python experiments/central_concept_check/cinii_report.py
```
