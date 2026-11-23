"""
make_example.py
===============
部分問題版 IR（docs/research_context.md「発散の処理の流れ」の案の形）の例を 1 件作る。
ゼミ資料に載せるためのもので、システムの処理としてはまだ作っていない。
divergence_module/ から実行する:

    .venv/bin/python experiments/subproblem_ir_example/make_example.py

入力は IR_1215 と，問題分割第2版の実際の出力（experiments/decomposer_v2/runs/v2/run1）の DP-001 / SP-001。
LLM は呼ばない。コードで項目を写して組み立てるだけである。
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))  # divergence_module/
sys.path.insert(0, os.path.join(ROOT, "src"))

from ir_loader import load_and_select  # noqa: E402

DECOMPOSITION = os.path.join(ROOT, "experiments", "decomposer_v2", "runs", "v2", "run1",
                             "problem_decomposition.json")
PATTERN_ID, SUBPROBLEM_ID = "DP-001", "SP-001"


def build(raw, pattern, sp):
    card = raw["objective_card"]
    evidence = {}
    for ev in sp.get("ir_evidence") or []:
        evidence.setdefault(ev["ir_item"], []).append(ev["quote"])
    return {
        "session_id": f"{raw['session_id']}/{pattern['pattern_id']}/{sp['subproblem_id']}",
        "revision": 0,
        "stage": None,  # 未定（指導教員・先行研究と確認する）
        "derived_from": {"session_id": raw["session_id"], "revision": raw["revision"],
                         "pattern_id": pattern["pattern_id"], "subproblem_id": sp["subproblem_id"]},
        "objective_card": {
            "target_user": card["target_user"],
            "problem": sp["problem"]["content"],
            "problem_root_explanation": evidence.get("problem", []),
            "contradiction": sp["contradiction"]["content"],
            "contradiction_root_explanation": evidence.get("contradiction", []),
            "objective": sp["objective"]["content"],
            "objective_root_explanation": evidence.get("objective", []),
            "value": card["value"],
            "background": card["background"],
            "extras": card["extras"],
        },
        "subproblem": {
            "name": sp["name"],
            "description": sp["description"],
            "search_intent": sp["search_intent"],
            "constraints": sp["constraints"],
            "scope_in": sp["scope_in"],
            "scope_out": [it["content"] if isinstance(it, dict) else it for it in sp["scope_out"]],
            "goal_elements": sp["goal_elements"],
            "quotes": {k: sp[k]["quotes"] for k in ("problem", "objective", "contradiction")},
            "ir_evidence": sp["ir_evidence"],
        },
        "refs": raw["refs"],
        "divergence_log": [{"process": "subproblem_ir",
                            "source": f"problem_decomposition（{pattern['pattern_id']}/{sp['subproblem_id']}）",
                            "created_at": "（作成時刻）"}],
    }


def main() -> int:
    os.chdir(ROOT)
    raw = load_and_select(os.path.join("data", "IR_1215.jsonl")).raw
    with open(DECOMPOSITION, encoding="utf-8") as f:
        data = json.load(f)
    pattern = next(p for p in data["patterns"] if p["pattern_id"] == PATTERN_ID)
    sp = next(s for s in pattern["subproblems"] if s["subproblem_id"] == SUBPROBLEM_ID)
    out = os.path.join(HERE, f"IR_1215_{PATTERN_ID}_{SUBPROBLEM_ID}.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(build(raw, pattern, sp), f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"[完了] {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
