# 部分問題版 IR の例（ゼミ資料 2026-11-13 の時点）

部分問題版 IR（`docs/research_context.md` の「発散の処理の流れ」）の例を 1 件、コードで組み立てたもの。ゼミ資料（`docs/23238486_ゼミ資料_1112.docx`）に載せるために作った。システムの処理としてはまだ作っていない。

| ファイル | 内容 |
|---|---|
| `make_example.py` | IR_1215 と、問題分割第2版の実際の出力（`experiments/decomposer_v2/runs/v2/run1`）の DP-001 / SP-001 から、部分問題版 IR を組み立てる。LLM は呼ばない |
| `IR_1215_DP-001_SP-001.json` | 出力（部分問題「親子の時間」の部分問題版 IR） |

```bash
# divergence_module/ から
.venv/bin/python experiments/subproblem_ir_example/make_example.py
```

## 注意: 今の方針とは形が違う

この例は、ゼミ資料の時点の案の形で作った。その後、2026-11-23 に次のとおり決めたため、今の方針とは形が違う（`docs/research_context.md` の「発散の処理の流れ」と「開発の前に決めたこと」）。

- background: この例では元の IR の全文を写している。今の方針では、部分問題が background から引用した部分だけにする（全文を写すと、解決策・企画案の生成に部分問題の外の情報が入るため）。
- stage: この例では未定（null）にしている。今の方針では `subproblem`（案）とする。

この例で、contradiction と objective の根拠（`*_root_explanation`）が空になっているのは、部分問題が problem と background からしか根拠を引用していないためである。今の方針でも、根拠は空になってよいとしている。
