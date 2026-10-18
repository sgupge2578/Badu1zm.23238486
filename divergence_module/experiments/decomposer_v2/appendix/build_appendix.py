"""
build_appendix.py
=================
報告書の別紙の素材（examples.md・prompt_v2.md）を，保存済みの結果から抜き出して作る。
新しい分析・判定・LLM の呼び出しはしない。divergence_module/ から実行する:

    .venv/bin/python experiments/decomposer_v2/appendix/build_appendix.py [--goal-run runN]

--goal-run は examples.md の 4 章（目標間の関係が達成条件に混ざった例）に使う第2版の run。
報告書の本文 4.4 で例に用いた run を指定する。指定しなければ 4 章は未選定のままにする。

選定ルール（examples.md の 0 章にも書く）:
  - 候補が複数あるときは，run ID → パターン ID → SP ID の昇順で先頭から選ぶ
    （J3 の組は，先のパターンの部分問題を A として (run, A のパターン, A の SP, B のパターン, B の SP) の順）
  - 判定は judgments/ の 3 回の判定の多数決（evalcommon.representative）を使う
"""

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(HERE)
sys.path.insert(0, EXP)

import evalcommon as ec  # noqa: E402
from ir_loader import load_and_select  # noqa: E402

RULES = [
    "候補が複数あるときは，run ID → パターン ID → SP ID の昇順で先頭から選ぶ（恣意的に選ばない）。"
    "組（2 章）は，先のパターンの部分問題を A とし，run ID → A のパターン ID → A の SP ID → B のパターン ID → B の SP ID の昇順とする。",
    "選んだ根拠（判定ラベル，多数決の票）を各例に添える。判定は gpt-4.1 による 3 回の判定の多数決（事前に定めた基準に基づく LLM 評価）。",
    "第1版と第2版の目標要素 ID を同一視しない（両版で目標要素の定義が異なるため）。版をまたぐ対応付けが必要な場合でも，"
    "既存の判定結果から機械的に特定できないときは選定せず報告する。新たな意味的判定は行わない。",
    "生成結果は要約・言い換えをせず原文のまま転記する。分量の目安と原文の全文掲載が両立しない場合は，原文を省略しない。",
]
LABEL_JA = {"almost_same": "ほぼ同じ", "partial": "一部重なる", "different": "異なる",
            "almost_whole": "元の IR とほぼ同じ", "part": "一部を扱う"}


def run_no(run: str) -> int:
    return int(run[3:])


def votes(rep) -> str:
    labels = rep["labels"]
    lab = rep["label"]
    return f"多数決の票 {labels.count(lab)}/3（3 回の判定：{'・'.join(LABEL_JA.get(x, x) for x in labels)}）"


def find_sp(data, pattern_id, sp_id):
    for p in data["patterns"]:
        if p["pattern_id"] == pattern_id:
            for sp in p["subproblems"]:
                if sp["subproblem_id"] == sp_id:
                    return p, sp
    raise KeyError((pattern_id, sp_id))


def sp_block(version, run, pattern, sp, label_prefix=""):
    """部分問題の name・problem・objective・scope_in を原文のまま書く。"""
    L = [f"**{label_prefix}{version} {run} / {pattern['pattern_id']}（{pattern['pattern_name']}） / {sp['subproblem_id']}**", ""]
    L.append(f"- name：{sp.get('name', '')}")
    for name in ("problem", "objective"):
        f = sp.get(name) or {}
        L.append(f"- {name}")
        L.append(f"  - content：{f.get('content', '')}")
        qs = f.get("quotes") or []
        L.append("  - quotes：" + (" / ".join(f"「{q}」" for q in qs) if qs else "（なし）"))
    L.append("- scope_in")
    for x in sp.get("scope_in") or []:
        L.append(f"  - {x}")
    if not sp.get("scope_in"):
        L.append("  - （なし）")
    L.append("")
    return L


def build_examples(goal_run, card, runs, items, reps):
    data = {(r["version"], r["run"]): r["data"] for r in runs}
    shortage = []
    L = ["# 別紙：問題分割プロンプト第1版・第2版の出力の例", "",
         "`experiments/decomposer_v2/` の保存済みの結果から，`appendix/build_appendix.py` で抜き出したもの。"
         "新しい分析・判定はしていない。v1＝第1版（subir），v2＝第2版（v2，全フラグ有効）。問題分割のモデルは gpt-5.5。", ""]
    L += ["## 0. 例の選び方", ""] + [f"- {x}" for x in RULES] + [""]

    L += ["## 1. 元の IR（IR_1215）", "",
          f"- problem：{card.problem}", f"- objective：{card.objective}", f"- contradiction：{card.contradiction}", ""]

    # ---- 2. 別パターンに「ほぼ同じ」部分問題ができた例 ----
    def key3(it):
        m = it["meta"]
        return (run_no(it["run"]), m["a_pattern"], m["a_id"], m["b_pattern"], m["b_id"])

    L += ["## 2. 別パターンに「ほぼ同じ」部分問題ができた例", "",
          "J3 は，異なるパターンの部分問題の組について，scope_in の意味の類似を判定したもの（判定に渡したのは scope_in だけ）。", ""]
    v2_same = sorted((it for it in items["J3"] if it["version"] == "v2"
                      and reps[it["item_id"]].get("label") == "almost_same"), key=key3)
    chosen = {"J3_v2": [], "J3_v1": None, "J4_whole": None, "J4_part": None}
    for n, it in enumerate(v2_same[:2], start=1):
        m = it["meta"]
        d = data[("v2", it["run"])]
        L += [f"### 2.{n} 第2版：J3 で「ほぼ同じ」と判定された組（{it['run']} / {m['a_pattern']} {m['a_id']} × {m['b_pattern']} {m['b_id']}）", "",
              f"- 判定：ほぼ同じ。{votes(reps[it['item_id']])}",
              f"- 選定理由：第2版で J3 が「ほぼ同じ」と判定した {len(v2_same)} 組のうち，選定ルールの順で {n} 番目", ""]
        pa, a = find_sp(d, m["a_pattern"], m["a_id"])
        pb, b = find_sp(d, m["b_pattern"], m["b_id"])
        L += sp_block("v2", it["run"], pa, a, "A：") + sp_block("v2", it["run"], pb, b, "B：")
        chosen["J3_v2"].append(it)
    if len(v2_same) < 2:
        shortage.append(f"2 章：第2版の「ほぼ同じ」の組が {len(v2_same)} 組しかない")

    v1_partial = sorted((it for it in items["J3"] if it["version"] == "v1"
                         and reps[it["item_id"]].get("label") == "partial"), key=key3)
    v1_same = [it for it in items["J3"] if it["version"] == "v1" and reps[it["item_id"]].get("label") == "almost_same"]
    if v1_partial:
        it = v1_partial[0]
        m = it["meta"]
        d = data[("v1", it["run"])]
        L += [f"### 2.3 第1版：一部重なると判定された比較例（ほぼ同じではない）（{it['run']} / {m['a_pattern']} {m['a_id']} × {m['b_pattern']} {m['b_id']}）", "",
              "**この組は J3 で「一部重なる」と判定された比較例であり，「ほぼ同じ」ではない。2.1・2.2 の第2版の例とは判定カテゴリが異なる。**", "",
              f"- 判定：一部重なる。{votes(reps[it['item_id']])}",
              f"- 選定理由：第1版で J3 が「ほぼ同じ」と判定した組は {len(v1_same)} 組。"
              f"そのため，「ほぼ同じ」に最も近いラベルである「一部重なる」の {len(v1_partial)} 組から，選定ルールの順で先頭を選んだ", ""]
        pa, a = find_sp(d, m["a_pattern"], m["a_id"])
        pb, b = find_sp(d, m["b_pattern"], m["b_id"])
        L += sp_block("v1", it["run"], pa, a, "A：") + sp_block("v1", it["run"], pb, b, "B：")
        chosen["J3_v1"] = it
    else:
        shortage.append("2 章：第1版に「一部重なる」の組がない")
        L += ["### 2.3 第1版：一部重なると判定された比較例（ほぼ同じではない）", "", "該当する組がないため選んでいない。", ""]

    # ---- 3. 統合課題の例 ----
    def key4(it):
        m = it["meta"]
        return (run_no(it["run"]), m["pattern_id"], m["subproblem_id"])

    L += ["## 3. 統合課題の例（第2版）", "",
          "J4 は，部分問題が元の IR をほぼ言い換えただけのものかを判定したもの。統合課題への J4 は参考として行った（PLAN.md 修正2）。", ""]
    integ = [it for it in items["J4"] if it["version"] == "v2" and it["meta"]["integration"]]
    for n, (lab, title) in enumerate((("almost_whole", "J4 で「元の IR とほぼ同じ」と判定された統合課題"),
                                      ("part", "J4 で「元の IR とほぼ同じ」と判定されなかった統合課題")), start=1):
        cands = sorted((it for it in integ if reps[it["item_id"]].get("label") == lab), key=key4)
        if not cands:
            shortage.append(f"3 章：{title}がない")
            L += [f"### 3.{n} {title}", "", "該当する統合課題がないため選んでいない。", ""]
            continue
        it = cands[0]
        m = it["meta"]
        d = data[("v2", it["run"])]
        p, sp = find_sp(d, m["pattern_id"], m["subproblem_id"])
        L += [f"### 3.{n} {title}（{it['run']} / {m['pattern_id']} / {m['subproblem_id']}）", "",
              f"- 判定：{LABEL_JA[lab]}。{votes(reps[it['item_id']])}",
              f"- 選定理由：該当する統合課題 {len(cands)} 件（統合課題は全 {len(integ)} 件）のうち，選定ルールの順で先頭", ""]
        L += sp_block("v2", it["run"], p, sp)
        chosen["J4_whole" if lab == "almost_whole" else "J4_part"] = it

    # ---- 4. 目標間の関係が達成条件に混ざった例 ----
    L += ["## 4. 目標間の関係が達成条件に混ざった例（第2版の目標要素抽出の出力）", ""]
    if goal_run:
        L += [f"対象 run：{goal_run}（報告書本文 4.4 で用いた run）", ""]
    L += ["第2版の 1 回目の呼び出し（目標要素の取り出し）の応答の本文（`runs/v2/<run>/calls.json` の 1 番目の呼び出しの content）から，"
          "objective_elements の G1〜G3 を原文のまま載せる。部分問題の記述ではない。", ""]
    if goal_run:
        with open(os.path.join(EXP, "runs", "v2", goal_run, "calls.json"), encoding="utf-8") as f:
            call1 = json.load(f)["calls"][0]
        els = json.loads(call1["content"])["objective_elements"]
        L += [f"- 取り出し元：`runs/v2/{goal_run}/calls.json` の 1 番目の呼び出し（開始 {call1['started_at']}）", ""]
        for el in els:
            L += [f"**v2 {goal_run} / {el.get('id', '')}**", "",
                  f"- content：{el.get('content', '')}",
                  "- conditions：" + (" / ".join(f"「{c}」" for c in el.get("conditions") or []) or "（なし）"),
                  "- quotes：" + (" / ".join(f"「{q}」" for q in el.get("quotes") or []) or "（なし）"), ""]
    else:
        shortage.append("4 章：報告書の本文 4.4 で例に用いた run が分からないため，選んでいない")
        L += ["**未選定。** 対象は「報告書の本文 4.4 で例に用いた run」だが，その run をリポジトリ内の資料から特定できなかったため，選んでいない。"
              "run を指定して `build_appendix.py --goal-run runN` を実行すると，この章が埋まる。", ""]
    return "\n".join(L), shortage, chosen


def build_prompt_md(run: str):
    path = os.path.join(EXP, "runs", "v2", run, "calls.json")
    with open(path, encoding="utf-8") as f:
        rec = json.load(f)
    calls = rec["calls"]
    with open(os.path.join(EXP, "runs", "v2", run, "problem_decomposition.json"), encoding="utf-8") as f:
        saved = json.load(f)
    has_text = all(("system" in c or "messages" in c) for c in calls)
    L = ["# 別紙：第2版の run1 で LLM へ送信したプロンプト", "",
         "**実行時に送信したプロンプトであり，IR の内容が埋め込まれている。コード上のテンプレートとは異なる。**", "",
         f"- 取り出し元：`experiments/decomposer_v2/runs/v2/{run}/calls.json`（`run.py` が記録した呼び出しの記録）",
         f"- 試行：{rec['started_at']} 〜 {rec['finished_at']}，終了コード {rec['exit_code']}，呼び出し {len(calls)} 回", ""]
    if not has_text:
        L += ["## プロンプトの全文について", "",
              "**呼び出しの記録には，送信した system・user プロンプトの全文が保存されていない。** "
              "記録にあるのは，各プロンプトの文字数（system_chars・user_chars）と，応答の本文（content）などだけである。"
              "指示に従い，コードからの再構成はしていない。", ""]
    # 結果の区分の根拠：記録の ok・応答の本文と，保存された分割結果との一致
    elements_saved = (saved.get("ir_analysis") or {}).get("objective_elements")
    for i, c in enumerate(calls, start=1):
        content = None
        try:
            content = json.loads(c.get("content") or "")
        except ValueError:
            pass
        role, kind, basis = "区分不明", "区分不明", "記録から区分できない"
        if isinstance(content, dict) and "objective_elements" in content:
            role = "目標要素の取り出し（1 回目の呼び出し）"
            if c.get("ok") and content["objective_elements"] == elements_saved:
                kind = "生成に採用された呼び出し"
                basis = "記録の ok が true。応答の objective_elements が，保存された分割結果の ir_analysis.objective_elements と一致する"
        elif isinstance(content, dict) and "patterns" in content:
            role = "問題分割（2 回目の呼び出し）"
            n_saved = [len(p["subproblems"]) for p in saved["patterns"]]
            n_resp = [len(p.get("subproblems") or []) for p in content["patterns"]]
            if c.get("ok") and n_saved == n_resp:
                kind = "生成に採用された呼び出し"
                basis = (f"記録の ok が true。応答のパターンごとの部分問題数 {n_resp} が，"
                         f"保存された分割結果の部分問題数 {n_saved} と一致する。この試行の呼び出しは {len(calls)} 回で，再試行の記録はない")
        L += [f"## 呼び出し {i}：{role}", "",
              f"- 呼び出しの順番：{i} / {len(calls)}",
              f"- 役割：{role}（応答の本文の内容から判断）",
              f"- 結果の区分：**{kind}**（根拠：{basis}）",
              f"- 時刻：{c.get('started_at')} 〜 {c.get('finished_at')}",
              f"- モデル：送った名前 {c.get('requested_model')}，応答の識別子 {c.get('response_model')}，temperature {c.get('temperature')}",
              f"- プロンプトの文字数：system {c.get('system_chars')}，user {c.get('user_chars')}",
              "", "### system", "", "（全文は記録に保存されていない）", "",
              "### user", "", "（全文は記録に保存されていない）", ""]
    return "\n".join(L), calls


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--goal-run", default=None)
    args = ap.parse_args()
    os.chdir(ec.ROOT)
    card = load_and_select("data/IR_1215.jsonl").objective_card
    runs, _ = ec.load_runs(os.path.join(EXP, "runs"))
    items = ec.build_items(runs, card)
    reps = ec.representative(items, ec.load_judgments(os.path.join(EXP, "judgments")))
    md, shortage, _ = build_examples(args.goal_run, card, runs, items, reps)
    with open(os.path.join(HERE, "examples.md"), "w", encoding="utf-8") as f:
        f.write(md)
    pmd, calls = build_prompt_md("run1")
    with open(os.path.join(HERE, "prompt_v2.md"), "w", encoding="utf-8") as f:
        f.write(pmd)
    print("[完了] examples.md, prompt_v2.md")
    for s in shortage:
        print("  候補不足:", s)
    return 0


if __name__ == "__main__":
    sys.exit(main())
