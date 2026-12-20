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


class SearchResolveTest(unittest.TestCase):
    """S2（検索・解き直し・点検）。CiNii の検索は差し替える。"""

    def test_s2_end_to_end(self):
        from unittest import mock
        import search_resolve
        from item_keyword_generator import build_item_keyword_prompt
        from models import Source

        ir = flow.with_contradiction_sentences(v1_of(fake_ir()), [S1, S2])
        items = si.inspection_items(ir)
        # 検索語の入力は項目の言葉だけ（解決策は入らない）
        _, user = build_item_keyword_prompt(items[0])
        self.assertIn(items[0]["content"], user)
        kw = {"facets": [{"facet": "f", "ja": ["a", "b", "c"], "en": ["x", "y", "z"]}],
              "queries": [{"target": "文献", "lang": "ja", "direction": "d", "query": "a AND b", "aim": "m"}]}
        src = Source(source_id="CR1", source_type="CiNii", title="t", abstract="ab")
        seeds = {"seeds": [{"source_id": "CR1", "idea_seed": "種", "related_ir_item": "problem"}]}
        solve = {"candidates": [{"direction": "方向", "used_source_ids": ["CR1"], "measures": [
            {"item_id": i, "measure": f"手立て{i}"} for i in ("G1", "G2", "C1", "C2")]}]}
        good = {"q1": "written", "q2": "yes", "evidence": "手立てG1", "reason": "r"}
        # G1 だけ検索する: 検索語 1 回・種 1 回・解き直し 1 回・点検 4 項目 × 3 回
        client = FakeClient([kw, seeds, solve] + [good] * 12)
        cfg = _config(cinii_app_id="dummy")
        with mock.patch.object(search_resolve, "fetch_for_item", return_value=[src]):
            res = search_resolve.run_s2(ir, items, ["G1"], client, cfg, "unused")
        self.assertEqual(client.responses, [])
        self.assertTrue(res["resolved"])
        self.assertEqual(res["items"][0]["seeds"][0]["item_id"], "G1")
        self.assertEqual(res["solve"]["candidates"][0]["used_source_ids"], ["CR1"])
        self.assertIn("項目 G1 の検索で得た文献", client.calls[2]["messages"][1]["content"])
        self.assertEqual(res["route"], si.ROUTE_DONE)

    def test_s2_without_sources_does_not_resolve(self):
        from unittest import mock
        import search_resolve

        ir = flow.with_contradiction_sentences(v1_of(fake_ir()), [S1, S2])
        items = si.inspection_items(ir)
        kw = {"facets": [{"facet": "f", "ja": ["a", "b", "c"], "en": ["x", "y", "z"]}],
              "queries": [{"target": "文献", "lang": "ja", "direction": "d", "query": "a", "aim": "m"}]}
        client = FakeClient([kw])
        with mock.patch.object(search_resolve, "fetch_for_item", return_value=[]):
            res = search_resolve.run_s2(ir, items, ["G1"], client, _config(cinii_app_id="x"), "unused")
        self.assertFalse(res["resolved"])
        self.assertEqual(res["n_sources"], 0)


class RawFlowTest(unittest.TestCase):
    """改訂案（2026-12-07）: 元の IR を直接解く形。"""

    def test_sentence_items_from_raw_ir(self):
        items = si.sentence_items(fake_ir())
        ids = [it["id"] for it in items]
        self.assertEqual(ids[-1], "X1")
        self.assertTrue(ids[0].startswith("O"))
        self.assertEqual([it["content"] for it in items if it["kind"] == si.KIND_CONTRADICTION], [S1, S2])
        self.assertEqual([it["id"] for it in si.sentence_items(fake_ir(), with_feasibility=False)][-1], "C2")

    def test_feasibility_marks(self):
        text = "母親は18時に調理する。\n・母親は18時に子どもと遊ぶ。"
        r = si.mark_for(si.KIND_FEASIBILITY, {"conflict": "found",
                                              "evidence": ["母親は18時に調理する", "母親は18時に子どもと遊ぶ"]}, text)
        self.assertEqual(r["mark"], NG)
        self.assertTrue(r["evidence_found"])
        self.assertEqual(si.mark_for(si.KIND_FEASIBILITY, {"conflict": "not_found", "evidence": []}, text)["mark"], OK)
        # 決められた値以外は悪い方
        self.assertEqual(si.mark_for(si.KIND_FEASIBILITY, {"conflict": "maybe"}, text)["mark"], NG)
        self.assertIn("同時に実行できない", si.build_inspection_prompt(si.feasibility_item(), text)["user"])

    def test_v3_criteria_only_adds_objective_lines(self):
        self.assertIn("達成したい状態の文なら", si.CRITERIA["v3"])
        self.assertNotIn("達成したい状態の文", si.CRITERIA["v2"])

    def test_raw_prompt_has_no_inspection_items(self):
        from direct_solver import build_raw_solve_prompt
        user = build_raw_solve_prompt(fake_ir())["user"]
        for word in ("objective_elements", "contradiction_sentences", "G1", "C1", "item_id"):
            self.assertNotIn(word, user)
        seeded = build_raw_solve_prompt(fake_ir(), seeds=[{"source_id": "CR1", "source_title": "t",
                                                          "idea_seed": "種", "item_id": "O1"}])["user"]
        self.assertIn("used_source_ids", seeded)
        self.assertNotIn("O1", seeded)

    def test_raw_flow_s1_search_s2_pool(self):
        """S1 で △ → S2（解き直しは △ のまま）→ S1 と S2 を合わせても △ → S3 で目標の要素 2 件 → decompose。"""
        from unittest import mock
        import search_resolve
        from models import Source

        ir = fake_ir()
        n_items = len(si.sentence_items(ir))  # O の文の数 + 2 + X1
        solve = {"candidates": [{"direction": "方向A", "measures": ["手立てA"]}]}
        unsure = {"q1": "written", "q2": "no", "evidence": "手立てA", "reason": "r"}
        x1_ok = {"conflict": "not_found", "evidence": [], "reason": "r"}
        s1_judgments = [unsure] * 3 * (n_items - 1) + [x1_ok] * 3
        kw = {"facets": [{"facet": f"f{i}", "ja": [f"a{i}", f"b{i}", f"c{i}"], "en": [f"x{i}", f"y{i}", f"z{i}"]}
                         for i in range(5)],
              "queries": [{"target": "文献", "lang": "ja", "direction": "d", "query": "a", "aim": "m"}]}
        src = Source(source_id="CR1", source_type="CiNii", title="t", abstract="ab")
        seeds = {"seeds": [{"source_id": "CR1", "idea_seed": "種", "related_ir_item": "problem"}]}
        resolve = {"candidates": [{"direction": "方向R", "used_source_ids": ["CR1"], "measures": ["手立てR"]}]}
        unsure_r = dict(unsure, evidence="手立てR")
        s2_judgments = [unsure_r] * 3 * (n_items - 1) + [x1_ok] * 3
        targets = n_items - 1  # X1 以外はすべて △
        responses = ([solve] + s1_judgments + [kw, seeds] * targets + [resolve] + s2_judgments
                     + [v1_of(ir)] + [{"label": "target", "evidence": "e", "reason": "r"}] * 6)
        client = FakeClient(responses)
        captured = {}

        def fake_fetch(keywords, appid, cache_dir, cinii=None):
            captured["opts"] = cinii
            return [src]

        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(search_resolve, "fetch_for_item", side_effect=fake_fetch):
            res = flow.run_raw_flow(ir, client, _config(cinii_app_id="dummy"), d, "unused")
            for name in ("s1.json", "s2.json", "flow.json", "flow.md", "ir_s3.json"):
                self.assertTrue(os.path.exists(os.path.join(d, name)), name)
        self.assertEqual(client.responses, [])
        self.assertEqual([st["step"] for st in res["steps"]], ["S1", "S2", "S3"])
        self.assertEqual(res["steps"][0]["route"], si.ROUTE_SEARCH)
        # 印が同じなら S2 の候補を選ぶ
        self.assertEqual(res["steps"][1]["best_from"], "S2")
        self.assertEqual(res["final"]["candidate_id"], "R1")
        self.assertEqual(res["route"], flow.ROUTE_DECOMPOSE)
        # 観点ごとに 1 語ずつ（5 観点 → 5 語）
        self.assertEqual(captured["opts"]["num_queries"], 5)
        # S1 の解き方のプロンプトには点検の項目が入らない
        self.assertNotIn("objective_elements", client.calls[0]["messages"][1]["content"])
        # 解き直しには S1 の解決策を渡さない
        resolve_prompt = client.calls[1 + len(s1_judgments) + 2 * targets]["messages"][1]["content"]
        self.assertNotIn("手立てA", resolve_prompt)
        self.assertIn("種", resolve_prompt)
        # 元の IR は変えない
        self.assertNotIn("objective_elements", ir["objective_card"])

    def test_raw_flow_done_at_s1_plan_a(self):
        """案 A（search_when_done=False）: S1 で完了したら検索しない。"""
        ir = fake_ir()
        n_items = len(si.sentence_items(ir))
        solve = {"candidates": [{"direction": "方向A", "measures": ["手立てA"]}]}
        ok = {"q1": "written", "q2": "yes", "evidence": "手立てA", "reason": "r"}
        x1_ok = {"conflict": "not_found", "evidence": [], "reason": "r"}
        client = FakeClient([solve] + [ok] * 3 * (n_items - 1) + [x1_ok] * 3)
        with tempfile.TemporaryDirectory() as d:
            res = flow.run_raw_flow(ir, client, _config(), d, "unused", search_when_done=False)
            self.assertFalse(os.path.exists(os.path.join(d, "s2.json")))
        self.assertEqual(client.responses, [])
        self.assertEqual([st["step"] for st in res["steps"]], ["S1"])
        self.assertEqual(res["route"], si.ROUTE_DONE)
        self.assertEqual(res["final"]["confidence"], 1.0)

    def test_raw_flow_done_at_s1_plan_b(self):
        """案 B（既定）: S1 で完了しても，X1 を除くすべての項目を 1 回ずつ検索して解き直す。行き先は完了のまま。"""
        from unittest import mock
        import search_resolve
        from models import Source

        ir = fake_ir()
        items = si.sentence_items(ir)
        n_items = len(items)
        solve = {"candidates": [{"direction": "方向A", "measures": ["手立てA"]}]}
        ok = {"q1": "written", "q2": "yes", "evidence": "手立てA", "reason": "r"}
        x1_ok = {"conflict": "not_found", "evidence": [], "reason": "r"}
        kw = {"facets": [{"facet": f"f{i}", "ja": [f"a{i}", f"b{i}", f"c{i}"], "en": [f"x{i}", f"y{i}", f"z{i}"]}
                         for i in range(2)],
              "queries": [{"target": "文献", "lang": "ja", "direction": "d", "query": "a", "aim": "m"}]}
        src = Source(source_id="CR1", source_type="CiNii", title="t", abstract="ab")
        seeds = {"seeds": [{"source_id": "CR1", "idea_seed": "種", "related_ir_item": "problem"}]}
        resolve = {"candidates": [{"direction": "方向R", "used_source_ids": ["CR1"], "measures": ["手立てR"]}]}
        ok_r = dict(ok, evidence="手立てR")
        targets = n_items - 1  # X1 以外のすべて
        responses = ([solve] + [ok] * 3 * targets + [x1_ok] * 3 + [kw, seeds] * targets + [resolve]
                     + [ok_r] * 3 * targets + [x1_ok] * 3)
        client = FakeClient(responses)
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(search_resolve, "fetch_for_item", return_value=[src]):
            res = flow.run_raw_flow(ir, client, _config(cinii_app_id="dummy"), d, "unused")
            self.assertTrue(os.path.exists(os.path.join(d, "s2.json")))
            self.assertFalse(os.path.exists(os.path.join(d, "ir_s3.json")))
        self.assertEqual(client.responses, [])
        self.assertEqual([st["step"] for st in res["steps"]], ["S1", "S2"])
        self.assertEqual(res["steps"][1]["trigger"], "done")
        self.assertEqual(res["steps"][1]["targets"], [it["id"] for it in items if it["id"] != "X1"])
        self.assertEqual(res["route"], si.ROUTE_DONE)
        self.assertTrue(res["search_when_done"])
        # 印が同じなら，文献を使った S2 の候補を選ぶ
        self.assertEqual(res["final"]["candidate_id"], "R1")
        self.assertEqual(res["final"]["from"], "S2")


class IdeaPromptTest(unittest.TestCase):
    def test_solution_section_is_optional(self):
        from idea_generator import build_prompt
        from ir_loader import normalize_objective_card
        card = normalize_objective_card(fake_ir()["objective_card"])
        _, plain = build_prompt(card, {}, [], [], 3)
        _, with_sol = build_prompt(card, {}, [], [], 3, solution_text="解決策の文")
        self.assertNotIn("3d.", plain)
        self.assertIn("## 3d.", with_sol)
        self.assertIn("解決策の文", with_sol)
        self.assertEqual(with_sol.replace(with_sol[with_sol.index("\n\n## 3d."):with_sol.index("## 4.")], "\n\n"), plain)


if __name__ == "__main__":
    unittest.main()
