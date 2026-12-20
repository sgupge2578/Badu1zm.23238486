"""部分問題版 IR の生成（subproblem_ir_builder）のテスト。LLM は呼ばない。架空の IR を使う。"""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import subproblem_ir_builder as b  # noqa: E402
from ir_loader import load_and_select  # noqa: E402
from solution_inspector import sentence_items  # noqa: E402


def _sp(sid, goals, ctype="regular"):
    return {
        "subproblem_id": sid, "name": f"名前{sid}", "description": "説明。",
        "decomposition_axis": "objective_element", "search_intent": "探す知見。",
        "constraints": ["朝7〜8時"], "linked_ir_items": ["problem", "objective", "background"],
        "target_user": "会社員の利用者。", "value": "朝に余裕ができる。", "background": "背景全文。",
        "problem": {"content": "朝の支度が重なる。", "quotes": ["朝は支度が重なる。"]},
        "objective": {"content": "朝食を食べる。", "quotes": ["朝食を食べ"]},
        "contradiction": {"content": "早起きは避けたい。", "quotes": ["早起きは避けたい。"]},
        "goal_elements": goals, "scope_in": ["朝食"], "scope_out": [{"content": "通勤", "subproblem_ids": []}],
        "ir_evidence": [
            {"ir_item": "problem", "quote": "朝は支度が重なる。"},
            {"ir_item": "problem", "quote": "支度に20分かかる"},
            {"ir_item": "background", "quote": "朝は7時に起きる。"},
            {"ir_item": "background", "quote": "出勤は8時。"},
            {"ir_item": "value", "quote": "朝に余裕ができる。"},
        ],
        "subproblem_type": ctype, "related_subproblem_ids": [], "overlaps": [], "quote_sources": [],
    }


def parent_ir():
    return {
        "session_id": "s-1", "revision": 2, "stage": "evidence",
        "objective_card": {
            "target_user": "会社員の利用者。", "target_user_root_explanation": ["勤務の記述がある。"],
            "problem": "朝は支度が重なる。夜も忙しい。",
            "problem_root_explanation": ["支度に20分かかる（[1]）。", "夜は買い物（[2]）。"],
            "contradiction": "早起きは避けたい。", "contradiction_sentences": ["早起きは避けたい。"],
            "contradiction_root_explanation": ["睡眠を大事にしている。"],
            "objective": "朝食を食べ，身支度を終える状態。", "objective_root_explanation": ["理想の朝。"],
            "value": "朝に余裕ができる。", "value_root_explanation": ["パンを買えば楽（[3]）。"],
            "background": "朝は7時に起きる。出勤は8時。夜は買い物に行く。",
            "extras": ["7時起床"], "quality": {"is_consistent": True}, "refs": [],
            "objective_elements": [{"id": "G1", "content": "朝食を食べる", "conditions": [], "quotes": []},
                                   {"id": "G2", "content": "身支度を終える", "conditions": [], "quotes": []}],
        },
        "log": {"saved_at": "x"}, "refs": [{"type": "upload"}],
        "divergence_log": [{"process": "problem_decomposition/goal_elements"}],
        "problem_decomposition": {
            "patterns": [
                {"pattern_id": "DP-001", "pattern_name": "目標別", "viewpoint": "目標ごと",
                 "subproblems": [_sp("SP-001", ["G1"]), _sp("SP-002", ["G2"]),
                                 _sp("SP-003", ["G1", "G2"], "integration")]},
                {"pattern_id": "DP-002", "pattern_name": "場面別", "viewpoint": "場面ごと",
                 "subproblems": [_sp("SP-004", ["G1"]), _sp("SP-005", ["G2"])]},
            ],
            "filter": {"usable_pattern_ids": ["DP-001"]},
        },
    }


class BuildTest(unittest.TestCase):
    def test_only_regular_subproblems_of_usable_patterns(self):
        irs = b.build_all(parent_ir())
        self.assertEqual([b.file_name(i) for i in irs], ["DP-001_SP-001.json", "DP-001_SP-002.json"])

    def test_shape(self):
        ir = b.build_all(parent_ir())[0]
        self.assertEqual(ir["session_id"], "s-1/DP-001/SP-001")
        self.assertEqual((ir["stage"], ir["revision"]), ("subproblem", 1))
        self.assertEqual(ir["derived_from"], {"session_id": "s-1", "revision": 2,
                                              "pattern_id": "DP-001", "subproblem_id": "SP-001"})
        self.assertNotIn("log", ir)
        self.assertNotIn("problem_decomposition", ir)
        self.assertEqual([e["process"] for e in ir["divergence_log"]], [b.PROCESS_BUILD])
        card = ir["objective_card"]
        self.assertEqual(card["problem"], "朝の支度が重なる。")
        self.assertEqual(card["objective"], "朝食を食べる。")
        self.assertEqual(card["contradiction"], "早起きは避けたい。")
        self.assertEqual(card["target_user"], "会社員の利用者。")
        self.assertEqual(card["value"], "朝に余裕ができる。")
        # 説明は ir_evidence の引用だけ（元の説明は写さない）
        self.assertEqual(card["problem_root_explanation"], ["朝は支度が重なる。", "支度に20分かかる"])
        self.assertEqual(card["value_root_explanation"], ["朝に余裕ができる。"])
        self.assertEqual(card["target_user_root_explanation"], [])
        self.assertEqual(card["objective_root_explanation"], [])
        # background は引用した部分だけ
        self.assertEqual(card["background"], "朝は7時に起きる。出勤は8時。")
        self.assertEqual(card["extras"], ["7時起床"])
        for key in ("quality", "objective_elements", "contradiction_sentences"):
            self.assertNotIn(key, card)
        # 目標の要素は ID だけ
        sub = ir["subproblem"]
        self.assertEqual(sub["goal_elements"], ["G1"])
        self.assertEqual(sub["quotes"]["contradiction"], ["早起きは避けたい。"])
        self.assertNotIn("conditions", json.dumps(ir, ensure_ascii=False))

    def test_no_unknown_strings(self):
        parent = parent_ir()
        for ir in b.build_all(parent):
            self.assertEqual(b.unknown_strings(ir, parent), [])
        ir["objective_card"]["background"] = "書き換えた背景。"
        ir["objective_card"]["problem"] = "元に無い課題。"
        self.assertEqual(b.unknown_strings(ir, parent), ["objective_card.background", "objective_card.problem"])

    def test_parent_unchanged(self):
        parent = parent_ir()
        before = json.dumps(parent, ensure_ascii=False, sort_keys=True)
        b.build_all(parent)
        self.assertEqual(json.dumps(parent, ensure_ascii=False, sort_keys=True), before)

    def test_readable_by_loader_and_inspector(self):
        with tempfile.TemporaryDirectory() as d:
            index = b.write_all(parent_ir(), d)
            self.assertEqual(index["count"], 2)
            path = os.path.join(d, "subproblem_ir", index["subproblem_irs"][0]["file"])
            rec = load_and_select(path)
            self.assertEqual(rec.session_id, "s-1/DP-001/SP-001")
            self.assertEqual(rec.objective_card.problem, "朝の支度が重なる。")
            self.assertEqual(rec.objective_card.background, "朝は7時に起きる。出勤は8時。")
            with open(path, encoding="utf-8") as f:
                items = sentence_items(json.load(f))
            self.assertEqual([i["id"] for i in items], ["O1", "C1", "X1"])

    def test_without_filter_uses_all_patterns(self):
        parent = parent_ir()
        del parent["problem_decomposition"]["filter"]
        self.assertEqual(len(b.build_all(parent)), 4)

    def test_errors(self):
        parent = parent_ir()
        parent["problem_decomposition"]["filter"]["usable_pattern_ids"] = []
        with self.assertRaises(b.SubproblemIRError):
            b.build_all(parent)
        with self.assertRaises(b.SubproblemIRError):
            b.build_all({"objective_card": {}})


if __name__ == "__main__":
    unittest.main()
