"""
test_direct_solve.py
====================
試行中の流れの S0・S1（direct_solve_flow・direct_solver・solution_inspector）の最小限のテスト。
LLM は呼ばない。架空の IR と偽のクライアントは test_ir_passthrough のものを使う。

    .venv/bin/python -m unittest tests.test_direct_solve -v
"""

import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, HERE)

from config import AppConfig  # noqa: E402
import direct_solve_flow as flow  # noqa: E402
from direct_solver import _parse_candidates, solution_text  # noqa: E402
import solution_inspector as si  # noqa: E402
from test_ir_passthrough import S1, S2, FakeClient, fake_ir, v1_of  # noqa: E402

OK, UN, NG = si.MARK_OK, si.MARK_UNSURE, si.MARK_NG
TEXT = "週末にまとめて下ごしらえをする。\n・平日は温めるだけにする。"


def _config(**kw):
    return AppConfig(api_key="dummy", model="fake-model", temperature=None, **kw)


class MarkTest(unittest.TestCase):
    def test_marks_from_answers(self):
        ev = "平日は温めるだけにする"
        self.assertEqual(si.mark_from_answers({"q1": "written", "q2": "yes", "evidence": ev}, TEXT)["mark"], OK)
        self.assertEqual(si.mark_from_answers({"q1": "written", "q2": "no", "evidence": ev}, TEXT)["mark"], UN)
        self.assertEqual(si.mark_from_answers({"q1": "not_written", "q2": None}, TEXT)["mark"], NG)
        self.assertEqual(si.mark_from_answers({"q1": "conflicts", "q2": None, "evidence": ev}, TEXT)["mark"], NG)

    def test_evidence_not_in_solution_is_ng(self):
        r = si.mark_from_answers({"q1": "written", "q2": "yes", "evidence": "案にない文"}, TEXT)
        self.assertEqual(r["mark_before_evidence_check"], OK)
        self.assertEqual(r["mark"], NG)
        self.assertFalse(r["evidence_found"])

    def test_evidence_ignores_whitespace(self):
        self.assertTrue(si.evidence_in_solution("平日は 温めるだけ", TEXT))
        self.assertFalse(si.evidence_in_solution("", TEXT))

    def test_evidence_with_outer_brackets(self):
        text = "「自分で作った」と感じられる工程にする。"
        self.assertTrue(si.evidence_in_solution("「『自分で作った』と感じられる工程にする。」", text))
        self.assertFalse(si.evidence_in_solution("「案にない」", text))

    def test_evidence_joined_fragments(self):
        text = "週末に下ごしらえをする。\n・平日は温めるだけにする。\n・食後は食洗機を使う。"
        self.assertTrue(si.evidence_in_solution("週末に下ごしらえをする。」「食後は食洗機を使う。", text))
        self.assertTrue(si.evidence_in_solution("週末に下ごしらえをする。／食後は食洗機を使う", text))
        self.assertTrue(si.evidence_in_solution("平日は温めるだけ；食後は食洗機", text))
        self.assertFalse(si.evidence_in_solution("週末に下ごしらえをする。／案にない文", text))

    def test_invalid_answers_take_worse_side(self):
        ev = "平日は温めるだけにする"
        r = si.mark_from_answers({"q1": "written", "q2": "maybe", "evidence": ev}, TEXT)
        self.assertEqual(r["mark"], UN)
        self.assertFalse(r["answer_valid"])
        self.assertEqual(si.mark_from_answers({"q1": "??"}, TEXT)["mark"], NG)

    def test_aggregate(self):
        self.assertEqual(si.aggregate_marks([OK, OK, OK]), OK)
        self.assertEqual(si.aggregate_marks([OK, OK, UN]), UN)
        self.assertEqual(si.aggregate_marks([OK, OK, NG]), UN)
        self.assertEqual(si.aggregate_marks([NG, NG, OK]), NG)
        self.assertEqual(si.aggregate_marks([NG, UN, NG]), NG)

    def test_route_and_best(self):
        self.assertEqual(si.route_of({"G1": OK, "C1": OK}), si.ROUTE_DONE)
        self.assertEqual(si.route_of({"G1": OK, "C1": UN}), si.ROUTE_SEARCH)
        self.assertEqual(si.route_of({"G1": NG, "C1": UN}), si.ROUTE_SPLIT)
        a = {"candidate_id": "S1", "counts": si.count_marks({"G1": NG, "G2": OK})}
        b = {"candidate_id": "S2", "counts": si.count_marks({"G1": UN, "G2": UN})}
        c = {"candidate_id": "S3", "counts": si.count_marks({"G1": UN, "G2": OK})}
        self.assertEqual(si.best_candidate([a, b, c])["candidate_id"], "S3")
        self.assertEqual(si.best_candidate([a, b])["candidate_id"], "S2")


class ItemsAndPromptTest(unittest.TestCase):
    def test_items_from_ir(self):
        ir = flow.with_contradiction_sentences(v1_of(fake_ir()), [S1, S2])
        items = si.inspection_items(ir)
        self.assertEqual([it["id"] for it in items], ["G1", "G2", "C1", "C2"])
        self.assertEqual(items[2]["quotes"], [S1])

    def test_items_need_goal_elements(self):
        with self.assertRaises(si.InspectionError):
            si.inspection_items(fake_ir())

    def test_solution_text_has_no_item_ids(self):
        cands = _parse_candidates({"candidates": [{"direction": "方向", "measures": [
            {"item_id": "G1", "measure": "手立て1"}, {"item_id": "X9", "measure": "余分"}]}]},
            ["G1", "G2"], 3)
        self.assertEqual(cands[0]["missing_item_ids"], ["G2"])
        self.assertEqual(cands[0]["extra_measures"], [{"item_id": "X9", "measure": "余分"}])
        text = solution_text(cands[0])
        self.assertEqual(text, "方向\n・手立て1")
        item = {"id": "G1", "kind": si.KIND_GOAL, "content": "c", "conditions": ["x"], "quotes": ["q"]}
        self.assertNotIn("G1", si.build_inspection_prompt(item, text)["user"])

    def test_candidates_are_capped(self):
        data = {"candidates": [{"direction": str(i), "measures": []} for i in range(5)]}
        self.assertEqual([c["candidate_id"] for c in _parse_candidates(data, ["G1"], 3)], ["S1", "S2", "S3"])


class ConfigTest(unittest.TestCase):
    def test_stage_models(self):
        cfg = AppConfig(api_key="dummy", model="fake-model", temperature=0.5,
                        solve_model="m-solve", inspect_temperature_is_default=True)
        self.assertEqual(cfg.for_solve().model, "m-solve")
        self.assertEqual(cfg.for_solve().temperature, 0.5)
        self.assertEqual(cfg.for_inspect().model, "fake-model")
        self.assertIsNone(cfg.for_inspect().temperature)


class FlowTest(unittest.TestCase):
    def test_s0_s1_end_to_end(self):
        ir = fake_ir()
        solve = {"candidates": [
            {"candidate_id": "A", "direction": "方向A", "measures": [
                {"item_id": i, "measure": f"手立て{i}"} for i in ("G1", "G2", "C1", "C2")]},
            {"candidate_id": "B", "direction": "方向B", "measures": [
                {"item_id": "G1", "measure": "手立てB"}]},
        ]}
        good = {"q1": "written", "q2": "yes", "evidence": "手立てG1", "reason": "r"}
        # 候補 A: G1 は引用が合うので ○，ほかの項目は引用が合わないので ×
        missing = dict(good, evidence="案にない文")
        judgments_a = [good] * 3 + [missing] * 9
        judgments_b = [{"q1": "not_written", "q2": None, "evidence": "", "reason": "r"}] * 12
        client = FakeClient([v1_of(ir), solve] + judgments_a + judgments_b)
        with tempfile.TemporaryDirectory() as d:
            result = flow.run_s0_s1(ir, client, _config(), d)
            for name in ("ir_s0.json", "ir_copy_check.json", "direct_solve.json", "direct_solve.md"):
                self.assertTrue(os.path.exists(os.path.join(d, name)), name)
            with open(os.path.join(d, "ir_s0.json"), encoding="utf-8") as f:
                saved = json.load(f)
        self.assertEqual(client.responses, [])
        self.assertEqual(result["inspections"][0]["marks"], {"G1": OK, "G2": NG, "C1": NG, "C2": NG})
        self.assertEqual(result["best_candidate_id"], "S1")
        self.assertEqual(result["route"], si.ROUTE_SPLIT)
        self.assertEqual(saved["objective_card"]["contradiction_sentences"], [S1, S2])
        self.assertEqual([e["process"] for e in saved["divergence_log"]],
                         [flow.PROCESS_GOALS, flow.PROCESS_SENTENCES, flow.PROCESS_SOLVE, flow.PROCESS_INSPECT])
        # 直接解いた解決策は IR に入れない
        self.assertNotIn("方向A", json.dumps(saved, ensure_ascii=False))
        # 元の IR は変えない
        self.assertNotIn("objective_elements", ir["objective_card"])


if __name__ == "__main__":
    unittest.main()
