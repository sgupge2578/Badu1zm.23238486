"""
summarize.py
============
予備判定（PLAN.md 変更3）の集計。pilot/judgments/*.jsonl から pilot/summary.md と pilot/summary.json を作る。
divergence_module/ から実行する:

    .venv/bin/python experiments/decomposition_8req/pilot/summarize.py
"""

import json
import os
import sys
from typing import Any, Dict, List

PILOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(PILOT))

import common_view as cv  # noqa: E402
from ir_loader import load_and_select  # noqa: E402

REPEATS = 3


def groups(judge: str, it: Dict[str, Any]) -> str:
    """集計の区分。E8 は同じパターン内（④-1）と異なるパターン（多様性）を分ける。"""
    if judge == "E8":
        return f"{it['version']}・{'同じパターン内' if it['meta']['scope'] == 'within' else '異なるパターン'}"
    return it["version"]


def short_input(it: Dict[str, Any]) -> List[str]:
    """割れた例の一覧に載せる入力の要点（判定に渡した値から取り出す）。"""
    v, m = it["values"], it["meta"]
    j = it["judge"]
    if j in ("E1", "E2"):
        return [f"内容: {v['content']}", f"引用: {v['quotes']}"]
    if j == "E8":
        return [f"A: {m['a_name']}", f"B: {m['b_name']}"]
    if j == "E9":
        return [f"記録された内容: {v['content']}", f"A: {v['a_name']}", f"B: {v['b_name']}"]
    if j == "E10":
        return ["扱うこと: " + v["scope_in"].replace("\n", " "), "扱わないこと: " + v["scope_out"].replace("\n", " ")]
    if j == "E13":
        return [f"引用した矛盾の文: {v['quote']}", f"部分問題: {m['name']}"]
    return [f"部分問題: {m['name']}"]


def detail(rec: Dict[str, Any]) -> str:
    out = rec.get("output") or {}
    if not isinstance(out, dict):
        return "（出力なし）"
    j = rec["judge"]
    extra = ""
    if j == "E6" and out.get("missing"):
        extra = f"／含まれていない: {out.get('missing')}"
    elif j == "E8" and out.get("common"):
        extra = "／重なる: " + "；".join(f"{c.get('a')}≈{c.get('b')}" for c in out["common"] if isinstance(c, dict))
    elif j == "E10" and out.get("conflicts"):
        extra = "／食い違い: " + "；".join(f"{c.get('scope_in')}⇔{c.get('scope_out')}"
                                      for c in out["conflicts"] if isinstance(c, dict))
    elif j == "E2" and out.get("goals"):
        extra = f"／目標: {out.get('goals')}"
    return f"{out.get('reason', '')}{extra}"


def main() -> int:
    os.chdir(cv.ROOT)
    card = load_and_select(os.path.join("data", "IR_1215.jsonl")).objective_card
    runs, _ = cv.load_runs(cv.RUNS_DIR)
    items = cv.build_items(runs, card)
    judg = cv.load_judgments(os.path.join(PILOT, "judgments"))

    lines = [
        "# 予備判定の集計（2026-11-03）",
        "",
        "> **予備判定であり、人による確認を経ていない。** 判定の基準は案（`pilot/prompts.md`）のままであり、"
        "評価の結果としては使わない（PLAN.md 変更3）。目的は、全体の傾向をつかむことと、"
        "3 回の判定が割れる例から基準のあいまいな箇所を見つけることである。",
        "",
        "- 判定: gpt-4.1、温度 0、各項目 3 回（シード 20261103〜20261105）。代表の判定は 3 回中 2 回以上の判定。",
        "- 「3 回一致しない」は、3 回の判定がすべて同じではなかった項目（判定保留を含む）。",
        "- E9 は第2版の通常の部分問題の overlaps だけ（PLAN.md 変更2、案 A）。",
        "- 割れた例の一覧の A・B は元の向き（名前の表示）。「A・B 入れ替え」と付いた理由は、判定に渡したときに A と B を入れ替えた回で、理由の中の A・B は逆になる。",
        "",
    ]
    summary: Dict[str, Any] = {}
    split_items: Dict[str, List[Dict[str, Any]]] = {}
    models = set()

    lines += ["## 1. ラベルの分布（代表の判定）", ""]
    for j in cv.JUDGES:
        labels = cv.LABELS[j]
        rows: Dict[str, Dict[str, Any]] = {}
        for it in items[j]:
            if not cv.judgeable(it):
                continue
            recs = judg.get(it["item_id"], {})
            labs = [recs[r]["label"] for r in range(1, REPEATS + 1) if r in recs]
            for r in recs.values():
                if r.get("response_model"):
                    models.add(r["response_model"])
            g = groups(j, it)
            row = rows.setdefault(g, {"n": 0, "missing": 0, "hold": 0, "split": 0, "invalid": 0,
                                      "evidence_ng": 0, "evidence_total": 0, **{lb: 0 for lb in labels}})
            row["n"] += 1
            if len(labs) < REPEATS:
                row["missing"] += 1
                continue
            row["invalid"] += sum(1 for lb in labs if lb == cv.INVALID)
            row["evidence_ng"] += sum(recs[r]["evidence"]["ng"] for r in range(1, REPEATS + 1))
            row["evidence_total"] += sum(recs[r]["evidence"]["total"] for r in range(1, REPEATS + 1))
            rep, status = cv.majority(labs)
            all3, _ = cv.agreement(labs)
            if status == "hold":
                row["hold"] += 1
            else:
                row[rep] += 1
            if not all3:
                row["split"] += 1
                split_items.setdefault(j, []).append({"item": it, "labels": labs, "rep": rep,
                                                      "recs": [recs[r] for r in range(1, REPEATS + 1)]})
        summary[j] = rows
        head = ["区分", "項目数"] + [f"{lb}（{cv.LABEL_JA[j][lb]}）" for lb in labels] + \
               ["判定保留", "3 回一致しない", "根拠の引用の不一致"]
        lines += [f"### {j}", "", "| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
        for g in sorted(rows):
            row = rows[g]
            done = row["n"] - row["missing"]
            cells = [g, str(row["n"]) + (f"（未判定 {row['missing']}）" if row["missing"] else "")]
            cells += [f"{row[lb]}（{row[lb] / done:.0%}）" if done else "－" for lb in labels]
            cells += [str(row["hold"]), f"{row['split']}（{row['split'] / done:.0%}）" if done else "－",
                      f"{row['evidence_ng']}/{row['evidence_total']}"]
            lines.append("| " + " | ".join(cells) + " |")
        excl = [it for it in items[j] if not cv.judgeable(it)]
        if excl:
            lines += ["", f"判定できない項目 {len(excl)} 件（{excl[0]['meta'].get('excluded', '')}）: "
                      + "、".join(it["item_id"] for it in excl)]
        lines.append("")

    lines += ["## 2. 3 回の判定が割れた例", "",
              "| 判定 | 3 回一致しない | うち判定保留 |", "|---|---|---|"]
    for j in cv.JUDGES:
        xs = split_items.get(j, [])
        lines.append(f"| {j} | {len(xs)} | {sum(1 for x in xs if x['rep'] is None)} |")
    lines.append("")
    for j in cv.JUDGES:
        xs = split_items.get(j, [])
        if not xs:
            continue
        lines += [f"### {j}（{len(xs)} 件）", ""]
        for x in sorted(xs, key=lambda x: x["item"]["item_id"]):
            it = x["item"]
            labs = " / ".join(cv.LABEL_JA[j].get(lb, lb) for lb in x["labels"])
            rep = cv.LABEL_JA[j].get(x["rep"], "判定保留") if x["rep"] else "判定保留"
            lines.append(f"- **{it['item_id']}**　3 回: {labs}　→ 代表: {rep}")
            for s in short_input(it):
                lines.append(f"  - {s}")
            for k, rec in enumerate(x["recs"], 1):
                sw = "、A・B 入れ替え" if rec.get("swapped") else ""
                lines.append(f"  - 理由{k}（{cv.LABEL_JA[j].get(rec['label'], rec['label'])}{sw}）: {detail(rec)}")
        lines.append("")

    lines += ["## 3. 記録", "", f"- API が返したモデルの識別子: {', '.join(sorted(models)) or '（なし）'}",
              "- 判定の記録: `pilot/judgments/<判定>.jsonl`（入力は `common_view.py` で再現できる）", ""]
    with open(os.path.join(PILOT, "summary.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    with open(os.path.join(PILOT, "summary.json"), "w", encoding="utf-8") as f:
        json.dump({"distribution": summary,
                   "split": {j: [{"item_id": x["item"]["item_id"], "labels": x["labels"], "rep": x["rep"]}
                                 for x in xs] for j, xs in split_items.items()},
                   "response_models": sorted(models)}, f, ensure_ascii=False, indent=1)
    print(f"[完了] {os.path.join(PILOT, 'summary.md')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
