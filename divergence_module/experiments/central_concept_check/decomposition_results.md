# 問題分割に「納得感」が出るか

判定: central_concepts.json の SP-003 の pattern（言い換えを含む）。「手作り関連」は related_pattern（手作り・こだわり・罪悪感など）に当たる部分問題の数。

| 実行 | パターン数 | 部分問題数 | 手作り関連の部分問題 | 納得感（言い換え含む）が出た部分問題 | 出た項目（name / description / search_intent / constraints） |
|---|---|---|---|---|---|
| run1 | 3 | 7 | 3 | 2 | 1 / 1 / 1 / 1 |
| run2 | 3 | 7 | 1 | 0 | 0 / 0 / 0 / 0 |
| run3 | 3 | 6 | 4 | 4 | 0 / 0 / 0 / 4 |
| run4 | 3 | 6 | 3 | 2 | 1 / 1 / 1 / 2 |
| run5 | 3 | 9 | 3 | 3 | 0 / 2 / 1 / 1 |
| 固定の分割結果（参考） | 3 | 6 | 2 | 2 | 1 / 0 / 0 / 1 |

## 納得感（言い換え含む）が出た部分問題

| 実行 | 部分問題 | 出た項目 | 一致した語 |
|---|---|---|---|
| run1 | DP-002/SP-004 手作りに対する納得感の要素 | name, description, search_intent | 納得 |
| run1 | DP-002/SP-005 時間短縮と料理の質のトレードオフ | constraints | 納得 |
| run3 | DP-001/SP-001 夕食準備の効率化 | constraints | 納得 |
| run3 | DP-002/SP-003 自炊と外部サービスのバランス | constraints | 手作り感 |
| run3 | DP-002/SP-004 食事の栄養バランスの維持 | constraints | 納得 |
| run3 | DP-003/SP-005 罪悪感の軽減方法 | constraints | 手作り感 |
| run4 | DP-001/SP-002 食事準備の効率化 | constraints | 納得 |
| run4 | DP-002/SP-003 手作り感と時間のトレードオフ | name, description, search_intent, constraints | 手作り感, 納得 |
| run5 | DP-002/SP-001 手作り食へのこだわり | description | 納得 |
| run5 | DP-002/SP-002 外食・総菜の選択肢 | description, search_intent | 納得 |
| run5 | DP-003/SP-001 罪悪感の軽減 | constraints | 手作り感 |
| 固定の分割結果（参考） | DP-002/SP-003 手作りの納得感を維持するための工夫 | name | 納得 |
| 固定の分割結果（参考） | DP-002/SP-004 外食や総菜利用に対する心理的障壁 | constraints | 納得 |