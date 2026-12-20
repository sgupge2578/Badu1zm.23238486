"""
test_decomposition_filter.py
============================
問題分割のフィルター（6要件）と，部分問題の作り直し・追加（2026-12-21）の最小限のテスト。
LLM は呼ばない。架空の IR と偽のクライアントは test_ir_passthrough のものを使う。

    .venv/bin/python -m unittest tests.test_decomposition_filter -v
"""

import copy
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, HERE)

import decomposition_filter as df  # noqa: E402
import direct_solve_flow as flow  # noqa: E402
import problem_decomposer_v2 as v2  # noqa: E402
import subproblem_rebuilder as rb  # noqa: E402
from ir_loader import normalize_objective_card  # noqa: E402
from test_ir_passthrough import S1, S2, FakeClient, _config, _sp, fake_ir, v1_of  # noqa: E402

OK6 = [{"label": "part", "missing": ["m"], "reason": "r"}] * 3 + \
      [{"label": "clear", "research_target": "t", "evidence": "e", "reason": "r"}] * 3
WHOLE6 = [{"label": "almost_whole", "missing": [], "reason": "範囲が絞られていない"}] * 3 + \
         [{"label": "clear", "research_target": "t", "evidence": "e", "reason": "r"}] * 3
TARGET = {"label": "target", "evidence": "e", "reason": "r"}
COND = {"label": "condition_only", "evidence": "e", "reason": "r"}


def sp(sid, goals, sentences, scope_out=("扱わないこと",)):
    d = _sp(sid, goals)
    d["contradiction"] = {"quotes": list(sentences)}
    d["scope_out"] = list(scope_out)
    return d


def pattern(pid, sps):
    return {"pattern_id": pid, "pattern_name": "p", "viewpoint": "v",
            "viewpoint_evidence": [{"ir_item": "problem", "quote": "蔵書の点検に手間がかかり"}],
            "reason": "r", "division_basis": "b", "difference_from_others": "d", "subproblems": sps}


def goal_ir():
    """S3 の後の IR（目標の要素と文の一覧を加えたもの）。"""
    return v2.with_contradiction_sentences(v1_of(fake_ir()), [S1, S2])


def decomposed(patterns):
    out = goal_ir()
    out["problem_decomposition"] = {"patterns": patterns}
    return out


def _decompose(client, ir=None, n=2):
    return v2.decompose_from_goal_ir(ir or goal_ir(), client, _config(), n, copy_check={})


class ProgramCheckTest(unittest.TestCase):
    def setUp(self):
        client = FakeClient([decomposed([pattern("DP-001", [sp("SP-001", ["G1"], [S1]),
                                                            sp("SP-002", ["G2"], [S2])])])])
        self.result = _decompose(client, n=1)
        self.card = normalize_objective_card(self.result.ir_record["objective_card"])
        self.sp = self.result.patterns[0].subproblems[0]

    def kinds(self, s):
        return [r["kind"] for r in df.program_check_subproblem(s, self.card, [S1, S2], ["G1", "G2"])]

    def test_good_subproblem_passes(self):
        self.assertEqual(self.kinds(self.sp), [])

    def test_each_reason(self):
        s = copy.deepcopy(self.sp)
        s.problem.quotes = ["IRにない文"]
        self.assertEqual(self.kinds(s), [df.KIND_QUOTE])
        s = copy.deepcopy(self.sp)
        s.contradiction.quotes = ["点検の正確さを保ちたい一方"]
        self.assertIn(df.KIND_SENTENCE, self.kinds(s))
        s = copy.deepcopy(self.sp)
        s.scope_out = []
        self.assertEqual(self.kinds(s), [df.KIND_SCOPE_EMPTY])
        s = copy.deepcopy(self.sp)
        s.scope_in = ["扱わない こと"]
        self.assertEqual(self.kinds(s), [df.KIND_SCOPE_SAME])
        s = copy.deepcopy(self.sp)
        s.goal_elements = ["G9"]
        self.assertEqual(self.kinds(s), [df.KIND_UNKNOWN_GOAL])

    def test_gaps_and_count(self):
        p = self.result.patterns[0]
        self.assertEqual(df.pattern_gaps(p, ["G1", "G2", "G3"], [S1, S2]),
                         {"unassigned_goals": ["G3"], "uncited_sentences": []})
        self.assertTrue(df.count_ok(p))
        p.subproblems = p.subproblems[:1]
        self.assertFalse(df.count_ok(p))

    def test_render_hides_ids(self):
        self.sp.name = "点検の手順"
        view = df.render_subproblem(self.sp)
        for word in ("SP-001", "G1", "ir_evidence"):
            self.assertNotIn(word, view)


class JudgeTest(unittest.TestCase):
    def test_reject_only_when_all_reject(self):
        client = FakeClient([COND, COND, TARGET])
        r = df.judge_n(client, _config(), "J1", {"content": "c", "quotes": "q"})
        self.assertFalse(r["rejected"])
        self.assertEqual(r["n_reject"], 2)

    def test_invalid_label_is_retried_and_not_counted(self):
        client = FakeClient([{"label": "maybe"}, {"label": "??"}, {"label": "x"}, COND, COND])
        r = df.judge_n(client, _config(), "J1", {"content": "c", "quotes": "q"})
        self.assertEqual(r["labels"], [None, "condition_only", "condition_only"])
        self.assertFalse(r["rejected"])

    def test_s3_redoes_extraction_for_condition_only(self):
        ir = fake_ir()
        responses = [v1_of(ir)] + [COND] * 3 + [TARGET] * 3 + [v1_of(ir)] + [TARGET] * 6
        client = FakeClient(responses)
        with tempfile.TemporaryDirectory() as d:
            res = flow.run_s3(ir, client, _config(), d)
            with open(os.path.join(d, "goal_check.json"), encoding="utf-8") as f:
                checks = json.load(f)["attempts"]
            with open(os.path.join(d, "ir_s3.json"), encoding="utf-8") as f:
                saved = json.load(f)
        self.assertEqual(client.responses, [])
        self.assertEqual(len(checks), 2)
        self.assertEqual(checks[0]["condition_only_ids"], ["G1"])
        self.assertEqual(res["route"], flow.ROUTE_DECOMPOSE)
        self.assertEqual(saved["divergence_log"][-1]["process"], flow.PROCESS_GOAL_CHECK)

    def test_s3_unresolved_when_condition_only_remains(self):
        ir = fake_ir()
        responses = ([v1_of(ir)] + [COND] * 3 + [TARGET] * 3) * 3
        with tempfile.TemporaryDirectory() as d:
            res = flow.run_s3(ir, FakeClient(responses), _config(), d)
        self.assertEqual(res["route"], flow.ROUTE_UNRESOLVED)
        self.assertEqual(res["goal_check"]["attempts"], 3)


class FromGoalIRTest(unittest.TestCase):
    def test_same_prompt_as_irw_call2(self):
        from test_ir_passthrough import _decompose as irw_decompose, _ok_responses
        _, irw_client, _ = irw_decompose(_ok_responses())
        v1 = v1_of(fake_ir())  # 文の一覧なし → コードが加える
        out = v2.with_contradiction_sentences(v1, [S1, S2])
        out["problem_decomposition"] = {"patterns": [pattern("DP-001", [sp("SP-001", ["G1", "G2"], [S1, S2]),
                                                                        sp("SP-002", ["G2"], [])])]}
        client = FakeClient([out])
        result = v2.decompose_from_goal_ir(v1, client, _config(), 3, copy_check={})
        self.assertEqual(client.calls[0]["messages"], irw_client.calls[1]["messages"])
        procs = [e["process"] for e in result.ir_record["divergence_log"]]
        self.assertEqual(procs, [v2.PROCESS_SENTENCES, v2.PROCESS_DECOMPOSITION, v2.PROCESS_POSTPROCESS])

    def test_needs_goal_elements(self):
        with self.assertRaises(v2.ProblemDecompositionError):
            v2.decompose_from_goal_ir(fake_ir(), FakeClient([]), _config(), 3)


class RebuildTest(unittest.TestCase):
    def test_spec_is_cut_from_decomposition_prompt(self):
        ir = goal_ir()
        spec, schema = rb.subproblem_spec(ir, normalize_objective_card(ir["objective_card"]))
        self.assertIn("# 部分問題の項目", spec)
        self.assertIn("# 守ること", spec)
        for word in ("subproblem_type", "related_subproblem_ids", "pattern_id は", "viewpoint_evidence",
                     "手順1"):
            self.assertNotIn(word, spec)
        self.assertIn('"subproblem": {', schema)
        self.assertNotIn('"subproblem_id"', schema)

    def test_filter_rebuilds_and_marks_unusable(self):
        """DP-001: SP-001 は境界で弾く → 作り直し。DP-002: E6 で弾く → 作り直し。通常の部分問題 1 件で使えない。"""
        pd = [pattern("DP-001", [sp("SP-001", ["G1"], [S1], scope_out=()), sp("SP-002", ["G2"], [S2])]),
              pattern("DP-002", [sp("SP-001", ["G1", "G2"], [S1, S2])])]
        rebuilt_a = {"subproblem": sp("X", ["G1"], [S1])}
        rebuilt_c = {"subproblem": dict(sp("X", ["G1", "G2"], [S1, S2]), name="作り直したC")}
        responses = [decomposed(pd), rebuilt_a] + OK6 + OK6 + WHOLE6 + [rebuilt_c] + OK6
        client = FakeClient(responses)
        result = _decompose(client)
        ir = result.ir_record
        card = normalize_objective_card(ir["objective_card"])
        rec = rb.filter_decomposition(result, ir, card, client, _config(), 2)
        self.assertEqual(client.responses, [])
        self.assertEqual(rec["summary"]["usable_pattern_ids"], ["DP-001"])
        self.assertEqual(rec["summary"]["rebuilds"], 2)
        self.assertEqual(rec["summary"]["unusable"][0]["reasons"][0]["kind"], "subproblem_count")
        # 作り直した部分問題は同じ ID・同じ位置に入る
        p1 = ir["problem_decomposition"]["patterns"][0]["subproblems"][0]
        self.assertEqual(p1["subproblem_id"], "SP-001")
        self.assertEqual(p1["scope_out"][0]["content"], "扱わないこと")
        self.assertEqual(ir["problem_decomposition"]["patterns"][1]["subproblems"][0]["name"], "作り直したC")
        # 作り直しの入力は IR で，理由は divergence_log の最後の記録にある
        rebuild_user = client.calls[1]["messages"][1]["content"]
        logged = json.loads(rebuild_user.split("# 入力IR\n", 1)[1].split("\n\n# 依頼", 1)[0])
        self.assertEqual(logged["divergence_log"][-1]["process"], rb.PROCESS_FILTER)
        self.assertEqual(logged["divergence_log"][-1]["reasons"][0]["kind"], df.KIND_SCOPE_EMPTY)
        procs = [e["process"] for e in ir["divergence_log"]]
        self.assertEqual(procs.count(rb.PROCESS_REBUILD), 2)
        self.assertEqual(procs[-1], rb.PROCESS_FILTER_RESULT)
        self.assertEqual(ir["problem_decomposition"]["filter"]["usable_pattern_ids"], ["DP-001"])

    def test_filter_removes_and_adds(self):
        """作り直しの上限 0: 弾いた部分問題を除き，足りなくなった目標・文を扱う部分問題を加える。"""
        pd = [pattern("DP-001", [sp("SP-001", ["G1"], [S1], scope_out=()), sp("SP-002", ["G2"], [S2]),
                                 sp("SP-003", ["G2"], [S2])])]
        added = {"subproblem": dict(sp("X", ["G1"], [S1]), name="加えた")}
        responses = [decomposed(pd)] + OK6 + OK6 + [added] + OK6
        client = FakeClient(responses)
        result = _decompose(client, n=1)
        ir = result.ir_record
        rec = rb.filter_decomposition(result, ir, normalize_objective_card(ir["objective_card"]),
                                      client, _config(), 1, max_rebuild=0)
        self.assertEqual(client.responses, [])
        p = rec["patterns"][0]
        self.assertEqual([r["subproblem_id"] for r in p["removed"]], ["SP-001"])
        self.assertEqual(p["n_add_calls"], 1)
        self.assertEqual(p["final_subproblem_ids"], ["SP-002", "SP-003", "SP-004"])
        self.assertTrue(p["usable"])
        add_user = client.calls[-7]["messages"][1]["content"]
        self.assertIn("# 依頼", add_user)
        logged = json.loads(add_user.split("# 入力IR\n", 1)[1].split("\n\n# 依頼", 1)[0])
        self.assertEqual(logged["divergence_log"][-1]["missing"],
                         {"unassigned_goal_ids": ["G1"], "uncited_contradiction_sentences": [S1]})
        self.assertEqual([e["process"] for e in ir["divergence_log"]].count(rb.PROCESS_REMOVE), 1)


class S4FlowTest(unittest.TestCase):
    def test_redo_decomposition_when_no_pattern_is_usable(self):
        bad = [pattern("DP-001", [sp("SP-001", ["G1", "G2"], [S1, S2])])]           # 1 件だけ → 使えない
        good = [pattern("DP-001", [sp("SP-001", ["G1"], [S1]), sp("SP-002", ["G2"], [S2])])]
        responses = [decomposed(bad)] + OK6 + [decomposed(good)] + OK6 + OK6
        client = FakeClient(responses)
        with tempfile.TemporaryDirectory() as d:
            res = flow.run_s4_filter(goal_ir(), client, _config(), d, num_patterns=1)
            for name in ("ir_s4.json", "ir_s4_try1_decomposed.json", "ir_s4_try2_decomposed.json",
                         "s4_filter.json", "s4_filter.md", "ir_copy_check_s4.json"):
                self.assertTrue(os.path.exists(os.path.join(d, name)), name)
        self.assertEqual(client.responses, [])
        self.assertEqual(res["n_tries"], 2)
        self.assertEqual(res["usable_pattern_ids"], ["DP-001"])
        self.assertEqual(res["route"], "filtered")


if __name__ == "__main__":
    unittest.main()
