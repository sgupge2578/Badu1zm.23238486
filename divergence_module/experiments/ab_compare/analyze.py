"""
analyze.py
==========
案 A と案 B の比較の集計。results.md と analysis.json に書く。divergence_module/ から実行する:

    .venv/bin/python experiments/ab_compare/analyze.py

比べること:
    * 企画案の IR との整合: 企画案ごとに IR の項目（目標の要素・contradiction の文）で点検した印
    * 外部情報の使われ方: 文献の件数・種の件数・企画案が挙げた実在の source_id
    * 多様性の目安: 発散観点の種類の数と，企画案どうしの文字 2-gram の Jaccard 係数の平均
      （表現の近さを見るだけの粗い目安。内容の違いは人が読んで判断する）
    * 企画案の一覧（人が読んで比べるため）
"""

import itertools
import json
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "src"))

import solution_inspector as si  # noqa: E402

MARKS = (si.MARK_OK, si.MARK_UNSURE, si.MARK_NG)
CONDS = ("A", "B")


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _bigrams(text):
    t = "".join(str(text).split())
    return {t[i:i + 2] for i in range(len(t) - 1)}


def _idea_body(idea):
    return idea["concept_name"] + idea["concept_summary"] + "".join(idea.get("main_features", []))


def _jaccard(a, b):
    return len(a & b) / len(a | b) if a | b else 0.0


def mean_pairwise(ideas):
    grams = [_bigrams(_idea_body(i)) for i in ideas]
    pairs = list(itertools.combinations(grams, 2))
    return round(sum(_jaccard(a, b) for a, b in pairs) / len(pairs), 3) if pairs else 0.0


def recheck_inspections(inspections):
    """保存した答えから今のコードで印を決め直す（direct_solve_check と同じ扱い）。"""
    out = []
    for ins in inspections:
        marks = {}
        for row in ins["items"]:
            ms = [si.mark_from_answers(j, ins["solution_text"])["mark"] for j in row["judgments"]]
            marks[row["item_id"]] = si.aggregate_marks(ms)
        out.append({"idea_id": ins["candidate_id"], "marks": marks})
    return out


def main():
    base = os.path.join(HERE, "runs")
    runs = sorted(d for d in os.listdir(base) if d.startswith("run"))
    lines = ["# 案 A と案 B の比較の結果", "", "analyze.py が書き出したもの。手で直さない。考察は README.md。", ""]
    summary = {}
    totals = {c: Counter() for c in CONDS}
    rows = []
    listing = []
    for r in runs:
        for c in CONDS:
            d = os.path.join(base, r, c)
            if os.path.exists(os.path.join(d, "failed.json")):
                rows.append(f"| {r} | {c} | 失敗 | | | | | | |")
                continue
            if not os.path.exists(os.path.join(d, "idea_inspection.json")):
                continue
            data = _load(os.path.join(d, "ideas.json"))
            rec, ideas = data["record"], data["ideas"]
            insp = recheck_inspections(_load(os.path.join(d, "idea_inspection.json")))
            all_ok = sum(1 for x in insp if all(m == si.MARK_OK for m in x["marks"].values()))
            cnt = Counter(m for x in insp for m in x["marks"].values())
            totals[c].update(cnt)
            totals[c]["ideas"] += len(ideas)
            totals[c]["ideas_all_ok"] += all_ok
            known = set()
            if c == "B" and os.path.exists(os.path.join(d, "s2.json")):
                s2 = _load(os.path.join(d, "s2.json"))
                known = {s["source_id"] for p in s2["items"] for s in p["sources"]}
            cited = sum(1 for i in ideas if any(s in known for s in i.get("source_ids", [])))
            fake = sum(1 for i in ideas for s in i.get("source_ids", []) if s not in known)
            persp = len({i.get("perspective", "") for i in ideas})
            sim = mean_pairwise(ideas)
            totals[c]["cited"] += cited
            totals[c]["fake_ids"] += fake
            s2info = ""
            if c == "B":
                s2info = (f"文献 {rec.get('n_sources')} 件・種 {rec.get('n_seeds')} 件，"
                          f"解き直し後 {' '.join(k + v for k, v in (rec.get('s2_best_marks') or {}).items())}")
            rows.append(f"| {r} | {c} | {len(ideas)}（{rec.get('generator_mode')}） | {all_ok} | "
                        + " / ".join(str(cnt[m]) for m in MARKS)
                        + f" | {cited} | {fake} | {persp} | {sim} | {s2info} |")
            listing.append((r, c, rec, ideas, insp))
            summary[f"{r}_{c}"] = {"ideas": len(ideas), "all_ok": all_ok, "marks": dict(cnt),
                                   "cited": cited, "fake_ids": fake, "perspectives": persp,
                                   "mean_bigram_jaccard": sim}
    lines += ["## 回と条件ごと", "",
              "| 回 | 条件 | 企画案（生成の経路） | 全項目 ○ の案 | 印 ○ / △ / ×（案 × 項目） | 実在の文献を挙げた案 | 実在しない source_id | 観点の種類 | 案どうしの 2-gram Jaccard 平均 | 検索（B） |",
              "|---|---|---|---|---|---|---|---|---|---|"] + rows
    lines += ["", "## 条件ごとの合計", "", "| 条件 | 企画案 | 全項目 ○ の案 | ○ | △ | × | 実在の文献を挙げた案 | 実在しない source_id |",
              "|---|---|---|---|---|---|---|---|"]
    for c in CONDS:
        t = totals[c]
        lines.append(f"| {c} | {t['ideas']} | {t['ideas_all_ok']} | {t[si.MARK_OK]} | {t[si.MARK_UNSURE]} | "
                     f"{t[si.MARK_NG]} | {t['cited']} | {t['fake_ids']} |")
    lines += ["", "## 企画案の一覧", ""]
    for r, c, rec, ideas, insp in listing:
        lines += [f"### {r} / 案 {c}", "", f"解決策（{rec.get('solution_from')}）:", "", "```", rec.get("solution_text", ""), "```", ""]
        marks = {x["idea_id"]: x["marks"] for x in insp}
        for i in ideas:
            m = " ".join(k + v for k, v in marks.get(i["idea_id"], {}).items())
            lines.append(f"- **{i['concept_name']}**（{i.get('perspective', '')}。点検: {m}。文献: {', '.join(i.get('source_ids', [])) or 'なし'}）")
            lines.append(f"  - {i['concept_summary']}")
            if i.get("novelty_reason"):
                lines.append(f"  - 新規性: {i['novelty_reason']}")
        lines.append("")
    with open(os.path.join(HERE, "results.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    with open(os.path.join(HERE, "analysis.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(json.dumps({c: dict(totals[c]) for c in CONDS}, ensure_ascii=False))


if __name__ == "__main__":
    main()
