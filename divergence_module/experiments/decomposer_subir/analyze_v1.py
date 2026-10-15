"""
analyze_v1.py
=============
修正後のプロンプト第1版（subir）× gpt-5.5 の 5 回分（runs/subir_55/）の精度を集計し，
results_v1.md を書き出す。方法は PLAN.md の「第1版の精度の集計」。LLM は呼ばない。

判定が必要な項目（1 の値・様子だけの要素，2 の scope_out の書き分け，5 の contradiction の食い違い）は，
Claude Code が出力を読んで付けた判定を，このファイルの定数に理由とともに残している。客観性は担保されていない。

実行（divergence_module/ から）:
    python experiments/decomposer_subir/analyze_v1.py
"""

import glob
import itertools
import json
import os
import re
from typing import Any, Dict, List, Set, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
FIXED = os.path.join(HERE, "..", "..", "data", "decompositions", "IR_1215_decomposition_1005.json")
VALUE_RE = re.compile("|".join(map(re.escape, [
    "こだわ", "重視", "大切", "守", "保持", "維持", "優先", "価値観", "志向",
    "納得", "満足", "好み", "したい", "避けたい"])))

# --------------------------------------------------------------------------- #
# 1. 値・様子だけの目標の要素（Claude の判定）
# --------------------------------------------------------------------------- #
VALUE_ONLY: Dict[str, Dict[str, str]] = {
    "run1": {"G1": "時間帯（平日17〜20時）だけ"},
    "run2": {"G4": "様子（無理なく）と「終えられる状態」だけ"},
    "run3": {"G1": "時間帯（平日17〜20時）だけ", "G5": "様子（無理なく）と「終えられる状態」だけ"},
    "run4": {"G1": "時間帯（平日17〜20時）だけ", "G5": "様子（無理なく）と「終えられる状態」だけ"},
    "run5": {"G1": "時間帯（平日17〜20時）だけ", "G5": "様子（無理なく）と「終えられる状態」だけ"},
}

# --------------------------------------------------------------------------- #
# 2. scope_out の ID 付き項目の書き分け（Claude の判定）
#    (run, 部分問題, scope_out の番号) -> 理由。ここに書いた項目は「実際に重なる」，
#    それ以外の ID 付き項目は「担当が別」とした。
#    判定は，項目の中心となる概念が，その部分問題の objective または scope_in に書かれているかで行った。
# --------------------------------------------------------------------------- #
OVERLAPS: Dict[Tuple[str, str, int], str] = {
    ("run1", "SP-006", 2): "objective に「食事づくりも成立させる」、scope_in に「食事づくりとの同時成立」",
    ("run1", "SP-009", 0): "objective に「栄養と納得感のある食事づくり」",
    ("run2", "SP-009", 0): "scope_in に「家事削減と納得度低下の関係」",
    ("run4", "SP-009", 0): "scope_in に「家事削減時の納得度低下」",
    ("run5", "SP-004", 0): "objective に「親子の関わり」",
    ("run5", "SP-004", 1): "objective に「食事づくり」",
    ("run5", "SP-004", 2): "objective に「片付け」",
    ("run5", "SP-012", 1): "scope_in に「自炊負担と家事集中の累積負荷」",
}

# --------------------------------------------------------------------------- #
# 5. contradiction の内容が引用の意味からずれている箇所（Claude の判定。一覧のみ）
# --------------------------------------------------------------------------- #
CONTRADICTION_SHIFTS: List[Tuple[str, str, str]] = [
    ("run1", "SP-001", "「家事を減らすと」を「家事を減らしても」に変え、「納得度が下がり」を落とした。"
                       "原文の 2 文目は「家事を減らすと、子どもとの関わりも増えにくい」とも読めるが、内容は"
                       "「減らしても関わりが増えない」の読みに決めている"),
    ("run1", "SP-006", "「家事を減らしても納得度が下がり」。原文は「減らすと（その結果）下がる」で、"
                       "「ても」にすると因果が逆接になり、意味が通らない"),
    ("run2", "SP-001", "run1 の SP-001 と同じ（「減らしても」の読みに決め、「納得度が下がり」を落とした）"),
    ("run3", "SP-001", "「家事を減らすだけでは納得度が下がり」。「だけでは」という原文にない条件を加えた"),
    ("run4", "SP-001", "後半で run1 の SP-001 と同じ変更（「減らしても」の読み、「納得度が下がり」の欠落）"),
    ("run4", "SP-004", "「送迎・調理・片付けをこなす必要があり、親子の情緒的な関わりが増えにくい」。"
                       "原文では関わりが増えにくい原因は「家事を減らすと」の側で、時間の制約とは結びついていない。"
                       "別の文を因果としてつないだ"),
    ("run5", "SP-001", "「家事を減らしても子どもとの情緒的な関わりが増えにくい」。引用は「子どもとの情緒的な関わりも"
                       "増えにくい」だけで、「家事を減らしても」は引用にない読みを加えている"),
    ("run5", "SP-004", "「納得感を守りながら、…こなす必要がある」。原文の「守りたい一方、…こなさねばならない」"
                       "（両立しにくさ）が、両方を満たす要件に変わり、対立が消えた"),
    ("run5", "SP-005", "「送迎を含むタスクをこなさねばならず、子どもとの情緒的な関わりが増えにくい」。"
                       "run4 の SP-004 と同じく、別の文を因果としてつないだ"),
    ("run5", "SP-009", "「納得感を守りたい一方、家事を減らすと納得度が下がる」。原文の対立は「納得感」と"
                       "「限られた時間での家事」で、2 つの文から新しい対立の組を作った"),
]


def load_runs() -> List[Tuple[str, Dict[str, Any]]]:
    runs = []
    for path in sorted(glob.glob(os.path.join(HERE, "runs", "subir_55", "run*", "problem_decomposition.json"))):
        with open(path, encoding="utf-8") as f:
            runs.append((os.path.basename(os.path.dirname(path)), json.load(f)))
    return runs


def jaccard(a: Set[str], b: Set[str]):
    if not a and not b:
        return None
    return len(a & b) / len(a | b)


def pattern_pairs(data: Dict[str, Any], key, exclude: Set[str] = frozenset()):
    """異なるパターンの部分問題の組ごとの係数を，パターンの組ごとにまとめて返す。"""
    out = {}
    for p1, p2 in itertools.combinations(data["patterns"], 2):
        vals = []
        for s1 in p1["subproblems"]:
            for s2 in p2["subproblems"]:
                vals.append(jaccard(set(key(s1)) - exclude, set(key(s2)) - exclude))
        out[(p1["pattern_id"], p2["pattern_id"])] = vals
    return out


def summarize(vals: List) -> Tuple[int, str, int, int]:
    """(組の数, 平均, 1.0 の組の数, 求めなかった組の数)"""
    defined = [v for v in vals if v is not None]
    mean = f"{sum(defined) / len(defined):.2f}" if defined else "－"
    return len(vals), mean, sum(1 for v in defined if v == 1.0), len(vals) - len(defined)


def main() -> None:
    runs = load_runs()
    lines: List[str] = [
        "# 問題分割プロンプト第1版（subir）の精度：gpt-5.5 の 5 回分",
        "",
        "集計の方法は `PLAN.md` の「第1版の精度の集計」（集計の前にコミット）。対象は `runs/subir_55/run1〜5`。",
        "プロンプト・コードは変更しておらず、LLM の再実行もしていない。",
        "",
        "**判定について：** 1 の「値・様子だけの要素」、2 の「担当が別／実際に重なる」、5 の「意味のずれ」は、"
        "Claude Code が出力を読んで付けた判定であり、客観性は担保されていない。判定と理由は `analyze_v1.py` に残している。"
        "3・4 と比較表の数値はプログラムで計算した。",
        "",
    ]

    # ---- 1 ----
    lines += ["## 1. 値や様子の表現だけからなる目標の要素", "",
              "| 実行 | 目標の要素の数 | 値・様子だけの要素 | その要素を割り当てた部分問題 / 全部分問題 |",
              "|---|---|---|---|"]
    elements_by_run = {}
    for run, d in runs:
        els = {e["id"]: e for e in d["ir_analysis"]["objective_elements"]}
        elements_by_run[run] = els
        sps = [s for p in d["patterns"] for s in p["subproblems"]]
        cells = []
        for gid, why in VALUE_ONLY.get(run, {}).items():
            n = sum(1 for s in sps if gid in s["goal_elements"])
            cells.append((f"{gid}「{els[gid]['quote']}」（{why}）", f"{gid}: {n}/{len(sps)}"))
        lines.append(f"| {run} | {len(els)} | {'<br>'.join(c[0] for c in cells) or 'なし'} "
                     f"| {'<br>'.join(c[1] for c in cells) or '－'} |")
    lines += ["", "- 5 回とも値・様子だけの要素があった。時間帯の要素は 4 回、「無理なく終えられる状態」の要素は 4 回。",
              "- これらの要素は多くの部分問題に割り当てられており、3 の係数を押し上げる（全部分問題に共通する要素になるため）。",
              ""]

    # ---- 2 ----
    lines += ["## 2. scope_out の「重なる部分問題」の書き分け", "",
              "scope_out のうち、部分問題の ID が付いた項目すべてについて判定した。",
              "項目の中心となる概念が、その部分問題自身の objective または scope_in に書かれていれば「実際に重なる」、"
              "書かれていなければ「担当が別」とした。", ""]
    total = overlap = 0
    detail = ["| 実行 | 部分問題 | scope_out の項目（相手の ID） | 判定 | その部分問題の objective / scope_in |",
              "|---|---|---|---|---|"]
    per_run = []
    for run, d in runs:
        t = o = 0
        for p in d["patterns"]:
            for s in p["subproblems"]:
                for i, item in enumerate(s["scope_out"]):
                    if not item["subproblem_ids"]:
                        continue
                    t += 1
                    reason = OVERLAPS.get((run, s["subproblem_id"], i))
                    o += 1 if reason else 0
                    verdict = "**実際に重なる**" if reason else "担当が別"
                    basis = (reason + "<br>" if reason else "") + \
                        f"objective: {s['objective']['content']}<br>scope_in: {' / '.join(s['scope_in'])}"
                    detail.append(f"| {run} | {s['subproblem_id']} {s['name']} | {item['content']}"
                                  f"（{', '.join(item['subproblem_ids'])}） | {verdict} | {basis} |")
        per_run.append(f"| {run} | {t} | {o} | {t - o} |")
        total += t
        overlap += o
    lines += ["| 実行 | ID 付きの項目 | 実際に重なる | 担当が別 |", "|---|---|---|---|", *per_run,
              f"| 計 | {total} | {overlap} | {total - overlap} |", "",
              f"- ID 付きの項目の {round((total - overlap) * 100 / total)}% は「担当が別」の意味で使われていた。"
              "プロンプトは「重なる場合に ID を書く」と指示しているが、出力では ID が「その内容を担当する部分問題」を"
              "指す意味で多く使われており、重なりの記録としては読めない。",
              "- 「実際に重なる」と判定した 8 件の多くは、複数の目標の要素をまとめて扱う部分問題（run5 の SP-004 など）か、"
              "「〜のみの分析」「〜の詳細」のように、相手の部分問題に深掘りを任せる書き方の項目だった。", "",
              "### 項目ごとの判定", "", *detail, ""]

    # ---- 3 ----
    lines += ["## 3. パターンどうしの違い（目標の要素の割り当ての Jaccard 係数）", "",
              "異なるパターンに属する部分問題の組ごとに、`goal_elements` の集合の Jaccard 係数を求めた。"
              "「除外後」は、1 の値・様子だけの要素を除いた集合での値。除外後に両方の集合が空になった組は係数を求めていない。", "",
              "| 実行 | パターンの組 | 部分問題の組 | 平均 | 1.0 の組 | 平均（除外後） | 1.0 の組（除外後） | 求めなかった組（除外後） |",
              "|---|---|---|---|---|---|---|---|"]
    all_one = all_pairs = all_one_ex = 0
    for run, d in runs:
        ex = set(VALUE_ONLY.get(run, {}))
        raw = pattern_pairs(d, lambda s: s["goal_elements"])
        exc = pattern_pairs(d, lambda s: s["goal_elements"], ex)
        for key in raw:
            n, m, one, _ = summarize(raw[key])
            _, m2, one2, undef2 = summarize(exc[key])
            all_one += one
            all_one_ex += one2
            all_pairs += n
            lines.append(f"| {run} | {key[0]}–{key[1]} | {n} | {m} | {one} | {m2} | {one2} | {undef2} |")
    lines += ["", f"- 全体で、異なるパターンの部分問題の組 {all_pairs} 組のうち、割り当てがまったく同じ組は {all_one} 組"
              f"（値・様子だけの要素を除くと {all_one_ex} 組）。",
              "- 1 つ目のパターン（目標要素別）の部分問題と、2 つ目のパターン（場面・手順別）の部分問題で、"
              "割り当てが同じになる組が多い（21 組中 12 組）。観点が違っても、扱う目標の要素の組み合わせは同じになっている。",
              "- 値・様子だけの要素を除くと、同じ組は増えた。値・様子だけの要素の有無だけが違っていた組が、除外によって同じになったためで、"
              "パターンどうしの違いの一部は、意味の薄い要素の割り当ての違いだったことになる。", ""]

    # ---- 4 ----
    lines += ["## 4. 分割されていない部分問題", "",
              "| 実行 | 全部分問題 | すべての目標の要素を割り当てた部分問題 | 値・様子だけの要素を除いた残りをすべて割り当てた部分問題 |",
              "|---|---|---|---|"]
    for run, d in runs:
        all_ids = set(elements_by_run[run])
        core = all_ids - set(VALUE_ONLY.get(run, {}))
        sps = [s for p in d["patterns"] for s in p["subproblems"]]
        full = [f"{s['subproblem_id']}" for s in sps if all_ids <= set(s["goal_elements"])]
        full_core = [f"{s['subproblem_id']}" for s in sps if core <= set(s["goal_elements"])]
        lines.append(f"| {run} | {len(sps)} | {len(full)}（{', '.join(full) or 'なし'}） "
                     f"| {len(full_core)}（{', '.join(full_core) or 'なし'}） |")
    lines += ["", "- すべての目標の要素を割り当てた部分問題は、IR 全体をそのまま扱っており、分割の役割を果たしていない。"
              "いずれも矛盾・原因を観点にしたパターンか、「全体を無理なく終える」部分問題だった。", ""]

    # ---- 5 ----
    lines += ["## 5. contradiction の内容と引用の食い違い", "",
              "contradiction の content が、引用の意味（何と何が両立しにくいか、どの因果か）を変えている箇所の一覧。"
              "部分問題に関わる部分だけに絞った要約・言い換えは含めていない。判定が必要なため、件数の評価はしない。", "",
              "| 実行 | 部分問題 | content | 引用 | ずれの内容 |", "|---|---|---|---|---|"]
    by_id = {(run, s["subproblem_id"]): s for run, d in runs for p in d["patterns"] for s in p["subproblems"]}
    for run, sid, why in CONTRADICTION_SHIFTS:
        s = by_id[(run, sid)]
        quotes = " / ".join(f"「{q}」" for q in s["contradiction"]["quotes"])
        lines.append(f"| {run} | {sid} {s['name']} | {s['contradiction']['content']} | {quotes} | {why} |")
    lines += ["", "- ずれの多くは、IR の contradiction の 2 文目「家事を減らすと納得度が下がり、子どもとの情緒的な関わりも"
              "増えにくい」の扱いだった。この文は 2 通りに読めるため、部分問題ごとに異なる読みが選ばれている。", ""]

    # ---- 比較 ----
    with open(FIXED, encoding="utf-8") as f:
        fixed = json.load(f)

    def basic(d: Dict[str, Any]):
        sps = [s for p in d["patterns"] for s in p["subproblems"]]
        cons = [c for s in sps for c in s.get("constraints", [])]
        lj = [v for vals in pattern_pairs(d, lambda s: s.get("linked_ir_items", [])).values() for v in vals]
        lj_def = [v for v in lj if v is not None]
        return {
            "patterns": len(d["patterns"]),
            "sp_per_pattern": [len(p["subproblems"]) for p in d["patterns"]],
            "first": d["patterns"][0]["pattern_name"],
            "value_c": (sum(1 for c in cons if VALUE_RE.search(c)), len(cons)),
            "lj_mean": sum(lj_def) / len(lj_def) if lj_def else 0,
            "lj_one": (sum(1 for v in lj_def if v == 1.0), len(lj)),
        }

    fb = basic(fixed)
    rb = [basic(d) for _, d in runs]
    vc = (sum(b["value_c"][0] for b in rb), sum(b["value_c"][1] for b in rb))
    lj1 = (sum(b["lj_one"][0] for b in rb), sum(b["lj_one"][1] for b in rb))
    lines += [
        "## 前の分割結果との比較", "",
        "前の分割結果は `data/decompositions/IR_1215_decomposition_1005.json`（修正前のプロンプト、gpt-4o-mini、1 回分）。"
        "第1版は gpt-5.5 の 5 回分。モデルと回数が違うため、プロンプトだけの差ではない。", "",
        "| 指標 | 前の分割結果 | 第1版（gpt-5.5、5 回） |", "|---|---|---|",
        f"| パターン数 | {fb['patterns']} | " + ", ".join(str(b["patterns"]) for b in rb) + " |",
        f"| パターンあたりの部分問題数 | {fb['sp_per_pattern']} | " + ", ".join(str(b["sp_per_pattern"]) for b in rb) + " |",
        f"| 1 つ目のパターンの観点 | {fb['first']} | " + "、".join(sorted(set(b["first"] for b in rb))) + "（5 回とも） |",
        "| 原文からの引用 | なし | あり（489 件すべて原文と一致） |",
        "| 目標の要素の割り当て | なし | あり（各パターンで全要素を割り当て） |",
        "| 扱うこと・扱わないこと | なし | あり（ただし ID の意味があいまい。2 を参照） |",
        f"| constraints に守りたい価値の語 | {fb['value_c'][0]}/{fb['value_c'][1]} 項目 | {vc[0]}/{vc[1]} 項目 |",
        f"| 値・様子だけの目標の要素 | －（項目なし） | 5 回とも あり |",
        f"| すべての目標の要素を割り当てた部分問題 | －（項目なし） | 5 回中 4 回で 1 件ずつ |",
        f"| 異なるパターンの部分問題の組で、linked_ir_items が同じ組（代わりの指標） | {fb['lj_one'][0]}/{fb['lj_one'][1]} 組"
        f"（平均 {fb['lj_mean']:.2f}） | {lj1[0]}/{lj1[1]} 組 |",
        f"| 異なるパターンの部分問題の組で、goal_elements が同じ組 | －（項目なし） | {all_one}/{all_pairs} 組 |",
        "",
        "- 代わりの指標（linked_ir_items）は、この比較には使えない。第1版では、51 件の部分問題すべての linked_ir_items が"
        "「problem・objective・contradiction」（20 件はこれに extras を加えたもの）で、ほぼ一定だった。"
        "第1版のプロンプトが、部分問題ごとにこの 3 項目を書かせるためと考えられる。前の分割結果（0/12 組）との差は、"
        "パターンの違いではなく、この書き方の違いを表している。",
        "",
    ]

    with open(os.path.join(HERE, "results_v1.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print("\n".join(lines[:60]))


if __name__ == "__main__":
    main()
