"""
compare_wording.py
==================
2026-12-21 に判定の基準 v3 と X1 のプロンプトの例文を替えた（IR_1215 の語から一般的な語へ）。
替える前（inspection_runs/v3）と替えた後（inspection_runs/v3_wording1221）の判定を，案ごとに比べる。
divergence_module/ から実行する:

    .venv/bin/python experiments/raw_solve_check/compare_wording.py

結果は wording_check.md に書く。替えた後の記録のプロンプトに新しい例文が入っていて，古い例文が
入っていないことも確かめる。
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "src"))

import solution_inspector as si  # noqa: E402

BEFORE = "v3"
AFTER = "v3_wording1221"
OLD_WORDS = ("子どもと関わる時間ができるだろう", "購入品を使うとし")
NEW_WORDS = {"X1": "一方は外部に任せるとし", "O1": "別のことに使える時間ができるだろう"}


def _load(name):
    with open(os.path.join(HERE, "inspection_runs", name, "judgments.json"), encoding="utf-8") as f:
        return json.load(f)


def _by_case(data):
    out = {}
    for j in data["judgments"]:
        out.setdefault(j["case_id"], []).append(j)
    return {k: sorted(v, key=lambda j: j["n"]) for k, v in out.items()}


def main() -> None:
    with open(os.path.join(HERE, "inspection_cases.json"), encoding="utf-8") as f:
        spec = json.load(f)
    before, after = _load(BEFORE), _load(AFTER)
    b, a = _by_case(before), _by_case(after)

    # 替えた後のプロンプトに新しい例文があり，古い例文がないこと
    prompt_ok = True
    for j in after["judgments"]:
        text = j.get("user_prompt", "")
        if any(w in text for w in OLD_WORDS) or NEW_WORDS[j["item_id"]] not in text:
            prompt_ok = False

    lines = ["# 例文を替えた後の判定の確認（2026-12-21）", "",
             "判定の基準 v3 と X1 のプロンプトの例文を，IR_1215 の語から一般的な語に替えた"
             "（README の「後で変えたこと」）。同じ案を替えた後の文面で 3 回ずつ判定し直し，"
             "替える前の判定と比べた。",
             "",
             f"- 替える前: inspection_runs/{BEFORE}（{before['started_at']}，モデル {before['model']}）",
             f"- 替えた後: inspection_runs/{AFTER}（{after['started_at']}，モデル {after['model']}，"
             f"応答したモデル {', '.join(after.get('response_models') or [])}）",
             f"- 替えた後の {len(after['judgments'])} 回のプロンプトに新しい例文があり，古い例文がない: "
             f"{'はい' if prompt_ok else 'いいえ'}",
             "", "| 案 | 期待 | 替える前 | まとめ | 替えた後 | まとめ | 期待と一致（前→後） |",
             "|---|---|---|---|---|---|---|"]
    hits = {}
    for case in spec["cases"]:
        cid = case["case_id"]
        mb = [j["mark"] for j in b.get(cid, [])]
        ma = [j["mark"] for j in a.get(cid, [])]
        ab = si.aggregate_marks(mb) if mb else ""
        aa = si.aggregate_marks(ma) if ma else ""
        exp = case["expected_mark"]
        key = case["item_id"]
        h = hits.setdefault(key, [0, 0, 0])
        h[0] += ab == exp
        h[1] += aa == exp
        h[2] += 1
        lines.append(f"| {cid} | {exp} | {''.join(mb)} | {ab} | {''.join(ma)} | {aa} | "
                     f"{'○' if ab == exp else '×'}→{'○' if aa == exp else '×'} |")
    lines += ["", "| 項目 | 期待と一致（替える前） | 期待と一致（替えた後） |", "|---|---|---|"]
    for key, (hb, ha, n) in hits.items():
        lines.append(f"| {key} | {hb} / {n} | {ha} / {n} |")
    with open(os.path.join(HERE, "wording_check.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
