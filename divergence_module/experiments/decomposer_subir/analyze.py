"""
analyze.py
==========
問題分割プロンプトの比較（PLAN.md）の出力を集計し，results.md を書き出す。
LLM は呼ばない。プログラムで数えられる指標だけを扱う。

実行（divergence_module/ から）:
    python experiments/decomposer_subir/analyze.py
"""

import glob
import json
import os
import re
from typing import Any, Dict, List

HERE = os.path.dirname(os.path.abspath(__file__))
CONDITIONS = [
    ("legacy_mini", "legacy", "gpt-4o-mini"),
    ("legacy_55", "legacy", "gpt-5.5"),
    ("subir_mini", "subir", "gpt-4o-mini"),
    ("subir_55", "subir", "gpt-5.5"),
]
# プロンプトごとの部分問題数の指示（legacy は 3〜6，subir は 2〜6）と共通の範囲
OWN_RANGE = {"legacy": (3, 6), "subir": (2, 6)}
COMMON_RANGE = (2, 6)
# 指標4：constraints に守りたい価値が入ったかの近似（PLAN.md に事前に記録した語）
VALUE_WORDS = ["こだわ", "重視", "大切", "守", "保持", "維持", "優先", "価値観", "志向",
               "納得", "満足", "好み", "したい", "避けたい"]
VALUE_RE = re.compile("|".join(map(re.escape, VALUE_WORDS)))
# 補助の指標（PLAN.md の追記）：出力スキーマの例の文字列をそのまま写したもの
SCHEMA_PLACEHOLDERS = {
    "目標の要素", "objective からの引用", "この観点を選んだ根拠となるIRの記述の引用",
    "部分問題に合わせた内容", "部分問題に合わせた内容（なければ空文字）", "problem からの引用",
    "contradiction からの引用", "扱うこと", "扱わないこと", "他の部分問題と重なる内容",
    "IRの項目名", "原文からの引用", "文献・特許から探したい知見", "IRに書かれた外部の制約",
    "観点のラベル", "部分問題の名前", "この部分問題で何を調べるか", "分割パターンの名前",
    "どの観点で分割したか", "なぜこの分割がIRに対して有効か",
}


def _strings(node: Any) -> List[str]:
    """JSON の値に含まれる文字列をすべて取り出す。"""
    if isinstance(node, str):
        return [node]
    if isinstance(node, list):
        return [s for x in node for s in _strings(x)]
    if isinstance(node, dict):
        return [s for k, x in node.items() if k not in ("validation", "note") for s in _strings(x)]
    return []


def _runs(cond: str) -> List[Dict[str, Any]]:
    """条件の各実行の problem_decomposition.json を読む（無い実行は飛ばす）。"""
    runs = []
    for path in sorted(glob.glob(os.path.join(HERE, "runs", cond, "run*", "problem_decomposition.json"))):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        data["_run"] = os.path.basename(os.path.dirname(path))
        runs.append(data)
    return runs


def _pct(a: int, b: int) -> str:
    return f"{a}/{b}（{a * 100 // b}%）" if b else "－"


def main() -> None:
    summary = [
        "| 条件 | プロンプト | モデル | 実行数 | 引用が原文と一致 | パターン数が3 | 部分問題数が指示の範囲内（パターン） "
        "| 同（2〜6） | LLM 出力で ID が重複した実行 | constraints に守りたい価値（項目／全項目） "
        "| 目標の要素がすべて割り当てられたパターン | 存在しない目標 ID の割り当て "
        "| 目標の要素の数（実行ごと） | スキーマの例の写し（件） |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    details: List[str] = []
    value_hits: List[str] = []
    for cond, prompt, model in CONDITIONS:
        runs = _runs(cond)
        if not runs:
            continue
        q_ok = q_total = 0
        pc_ok = 0
        own_ok = common_ok = n_patterns = 0
        dup_runs = 0
        c_total = c_value = 0
        cov_ok = cov_total = unknown = 0
        sp_counts: List[int] = []
        n_elements: List[int] = []
        placeholders = 0
        for r in runs:
            n_elements.append(len((r.get("ir_analysis") or {}).get("objective_elements") or []))
            placeholders += sum(1 for t in _strings({k: r[k] for k in ("ir_analysis", "patterns") if k in r})
                                if t.strip() in SCHEMA_PLACEHOLDERS)
            v = r.get("validation") or {}
            q_ok += (v.get("quotes") or {}).get("ok", 0)
            q_total += (v.get("quotes") or {}).get("total", 0)
            pc_ok += 1 if len(r["patterns"]) == 3 else 0
            if (v.get("ids") or {}).get("duplicate_ids_in_llm_output"):
                dup_runs += 1
            lo, hi = OWN_RANGE[prompt]
            for p in r["patterns"]:
                n = len(p["subproblems"])
                sp_counts.append(n)
                n_patterns += 1
                own_ok += 1 if lo <= n <= hi else 0
                common_ok += 1 if COMMON_RANGE[0] <= n <= COMMON_RANGE[1] else 0
                for sp in p["subproblems"]:
                    for c in sp.get("constraints", []):
                        c_total += 1
                        m = VALUE_RE.search(c)
                        if m:
                            c_value += 1
                            value_hits.append(f"| {cond} | {r['_run']} | {p['pattern_id']}/{sp['subproblem_id']} "
                                              f"| {c} | {m.group(0)} |")
            for pid, cov in (v.get("goal_coverage") or {}).items():
                cov_total += 1
                cov_ok += 1 if not cov.get("unassigned") else 0
                unknown += len(cov.get("unknown_ids") or [])
        summary.append(
            f"| {cond} | {prompt} | {model} | {len(runs)} | {_pct(q_ok, q_total)} | {_pct(pc_ok, len(runs))} "
            f"| {_pct(own_ok, n_patterns)} | {_pct(common_ok, n_patterns)} | {_pct(dup_runs, len(runs))} "
            f"| {_pct(c_value, c_total)} | {_pct(cov_ok, cov_total)} | {unknown if prompt == 'subir' else '－'} "
            f"| {n_elements if prompt == 'subir' else '－'} | {placeholders} |"
        )
        details.append(f"- {cond}: パターンごとの部分問題数 {sp_counts}")

    # 引用の不一致の一覧（subir）
    ng_lines = ["| 条件 | 実行 | 箇所 | 引用 |", "|---|---|---|---|"]
    for cond, prompt, _ in CONDITIONS:
        for r in _runs(cond):
            for ng in ((r.get("validation") or {}).get("quotes") or {}).get("ng", []):
                ng_lines.append(f"| {cond} | {r['_run']} | {ng['where']} | {ng['quote']} |")

    out = [
        "# 問題分割プロンプトの比較：集計（プログラムで数えた指標）",
        "",
        "指標の定義は `PLAN.md`。意味の判定が必要な指標は含まない。",
        "",
        "## 集計",
        "",
        *summary,
        "",
        "- 引用・目標の要素の割り当ては subir だけの指標（legacy は該当項目を出力しない）。",
        "- 「LLM 出力で ID が重複」は，コードが ID を振り直す前の値。",
        "",
        "## パターンごとの部分問題数",
        "",
        *details,
        "",
        "## constraints で守りたい価値の語に当たった項目（語の一致による近似）",
        "",
        "| 条件 | 実行 | 部分問題 | constraints の項目 | 当たった語 |",
        "|---|---|---|---|---|",
        *value_hits,
        "",
        "## 原文と一致しなかった引用",
        "",
        *ng_lines,
        "",
    ]
    with open(os.path.join(HERE, "results.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(out))
    print("\n".join(summary))


if __name__ == "__main__":
    main()
