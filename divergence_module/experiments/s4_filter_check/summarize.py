"""
summarize.py
============
runs/<回>/ の記録を集計し，summary.md に書く。divergence_module/ から実行する:

    .venv/bin/python experiments/s4_filter_check/summarize.py
"""

import collections
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
RUNS = os.path.join(HERE, "runs")


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main() -> None:
    lines = ["# S4 の分割とフィルターの集計", "",
             "| 回 | J1（G ごと） | 分割の試行 | 使える分割軸 | 作り直し | 追加 | 除いた部分問題 | API 呼び出し |",
             "|---|---|---|---|---|---|---|---|"]
    detail = []
    labels = collections.Counter()
    rejects = collections.Counter()
    for name in sorted(os.listdir(RUNS)):
        d = os.path.join(RUNS, name)
        if not os.path.isfile(os.path.join(d, "trial.json")):
            continue
        trial = _load(os.path.join(d, "trial.json"))
        j1 = " ".join(f"{k}:{''.join('t' if x == 'target' else ('c' if x else '?') for x in v)}"
                      for k, v in (trial.get("j1_labels") or {}).items())
        if not os.path.exists(os.path.join(d, "s4_filter.json")):
            lines.append(f"| {name} | {j1} | － | （{trial.get('stopped') or trial.get('error', '')[:60]}） | | | | "
                         f"{trial['n_api_calls']} |")
            continue
        rec = _load(os.path.join(d, "s4_filter.json"))
        last = rec["tries"][-1]["summary"]
        removed = sum(len(t["summary"]["removed_subproblems"]) for t in rec["tries"])
        rebuilds = sum(t["summary"]["rebuilds"] for t in rec["tries"])
        adds = sum(t["summary"]["adds"] for t in rec["tries"])
        lines.append(f"| {name} | {j1} | {rec['n_tries']} | {', '.join(last['usable_pattern_ids']) or 'なし'} | "
                     f"{rebuilds} | {adds} | {removed} | {trial['n_api_calls']} |")
        for t in rec["tries"]:
            detail += [f"## {name} 試行 {t['try']}", ""]
            for p in t["patterns"]:
                first = [e["subproblem_id"] for e in p["events"] if e["event"] == "check" and e["round"] == 1]
                state = "使える" if p["usable"] else "使えない " + "，".join(
                    f"{r['requirement']} {r['kind']}={r['detail']}" for r in p["unusable_reasons"])
                detail.append(f"- {p['pattern_id']}（最初の部分問題 {len(first)} 件 → 最後 "
                              f"{len(p['final_subproblem_ids'])} 件）: {state}")
                for e in p["events"]:
                    if e["event"] == "check":
                        for j in e["llm_judgments"]:
                            for x in j["labels"]:
                                labels[(j["judge"], x)] += 1
                        if not e["passed"]:
                            for r in e["reasons"]:
                                rejects[(r["requirement"], r["kind"])] += 1
                            detail.append(f"  - 弾いた: {e['subproblem_id']}（作り直し {e['rebuilds_before']} 回目の後）"
                                          + "；".join(f"{r['requirement']} {r['text']} {json.dumps(r['detail'], ensure_ascii=False)[:200]}"
                                                     for r in e["reasons"]))
                    elif e["event"] == "rebuild":
                        detail.append(f"  - 作り直し: {e['subproblem_id']} → {(e['after'] or {}).get('name', '（読めず）')}")
                    elif e["event"] == "add":
                        detail.append(f"  - 追加: {e['gaps']} → {(e['after'] or {}).get('name', '（読めず）')}")
                    elif e["event"] == "remove":
                        detail.append(f"  - 除いた: {e['subproblem_id']}")
            detail.append("")
    lines += ["", "## LLM の判定のラベル（全回・1 回ごと）", "", "| 判定 | ラベル | 回数 |", "|---|---|---|"]
    lines += [f"| {k[0]} | {k[1]} | {v} |" for k, v in sorted(labels.items(), key=lambda kv: str(kv[0]))]
    lines += ["", "## 弾いた理由（延べ）", "", "| 要件 | 種類 | 回数 |", "|---|---|---|"]
    lines += [f"| {k[0]} | {k[1]} | {v} |" for k, v in sorted(rejects.items())] or ["| － | なし | 0 |"]
    lines += ["", "# 回ごとの経過", ""] + detail
    with open(os.path.join(HERE, "summary.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
