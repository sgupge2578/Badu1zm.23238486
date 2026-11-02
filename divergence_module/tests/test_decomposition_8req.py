"""8 要件に基づく評価の共通の表示（experiments/decomposition_8req/common_view.py）のテスト。

架空の分割結果だけを使う。LLM は呼ばない。
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "experiments", "decomposition_8req"))
sys.path.insert(0, os.path.join(ROOT, "src"))

import common_view as cv  # noqa: E402
from models import ObjectiveCard  # noqa: E402


def _sp(sid, name, scope_in, scope_out, extra=None):
    sp = {"subproblem_id": sid, "name": name, "description": f"{name}の説明", "search_intent": "検索意図",
          "decomposition_axis": "objective_element", "goal_elements": ["G1"],
          "problem": {"content": "課題", "quotes": ["課題文"]},
          "objective": {"content": "目標", "quotes": ["目標文"]},
          "contradiction": {"content": "矛盾の内容そのもの", "quotes": ["矛盾文"]},
          "scope_in": scope_in, "scope_out": scope_out}
    sp.update(extra or {})
    return sp


def _runs():
    v1 = {"ir_analysis": {"objective_elements": [{"id": "G1", "element": "本を貸す", "quote": "本を貸す"}]},
          "patterns": [{"pattern_id": "DP-001", "subproblems": [
              _sp("SP-001", "貸出", ["貸出"], [{"content": "返却", "subproblem_ids": ["SP-002"]}]),
              _sp("SP-002", "返却", ["返却"], [{"content": "貸出", "subproblem_ids": ["SP-001"]}])]}]}
    reg = {"subproblem_type": "regular", "contradiction_note": "メモ"}
    v2 = {"ir_analysis": {"objective_elements": [
              {"id": "G1", "content": "本を貸す", "conditions": ["毎週"], "quotes": ["毎週本を貸す"]}]},
          "patterns": [{"pattern_id": "DP-001", "subproblems": [
              _sp("SP-001", "貸出", ["貸出"], [{"content": "返却", "subproblem_ids": []}],
                  dict(reg, overlaps=[{"subproblem_id": "SP-002", "content": "窓口"},
                                      {"subproblem_id": "SP-009", "content": "存在しない相手"}])),
              _sp("SP-002", "返却", ["返却"], [], reg),
              _sp("SP-003", "統合", ["両立"], [], {"subproblem_type": "integration"})]},
              {"pattern_id": "DP-002", "subproblems": [_sp("SP-004", "予約", ["予約"], [], reg)]}]}
    return [{"version": "v1", "run": "run1", "data": v1}, {"version": "v2", "run": "run1", "data": v2}]


class CommonViewTest(unittest.TestCase):
    def setUp(self):
        self.card = ObjectiveCard(problem="課題文", objective="目標文", contradiction="矛盾文。")
        self.items = cv.build_items(_runs(), self.card)

    def test_render_hides_version_specific_fields(self):
        text = cv.render_subproblem(_runs()[1]["data"]["patterns"][0]["subproblems"][0])
        for leak in ("SP-", "DP-", "overlaps", "メモ", "regular", "objective_element", "G1", "矛盾の内容そのもの"):
            self.assertNotIn(leak, text)
        self.assertIn("矛盾文", text)
        self.assertIn("返却", text)

    def test_counts(self):
        n = {j: len(v) for j, v in self.items.items()}
        self.assertEqual(n["E1"], 2)
        self.assertEqual(n["E6"], 5)  # 統合課題は除く（v1: 2，v2: 3）
        # 同じパターン内 v1: 1 組，v2: 1 組。異なるパターン v2: 2 組
        scopes = sorted(it["meta"]["scope"] for it in self.items["E8"])
        self.assertEqual(scopes, ["cross", "cross", "within", "within"])
        self.assertEqual(n["E13"], 5)

    def test_e9_only_v2_and_excludes_missing_partner(self):
        e9 = self.items["E9"]
        self.assertTrue(all(it["version"] == "v2" for it in e9))
        self.assertEqual(sum(1 for it in e9 if cv.judgeable(it)), 1)
        self.assertEqual(sum(1 for it in e9 if not cv.judgeable(it)), 1)

    def test_values_have_no_ids(self):
        for j, items in self.items.items():
            for it in items:
                if not cv.judgeable(it):
                    continue
                for v in it["values"].values():
                    self.assertNotIn("SP-0", v, j)
                    self.assertNotIn("DP-0", v, j)

    def test_parse_label(self):
        self.assertEqual(cv.parse_label("E8", {"label": "partial"}), "partial")
        self.assertEqual(cv.parse_label("E8", {"label": "part"}), cv.INVALID)
        self.assertEqual(cv.parse_label("E9", {"a_handles": True, "b_handles": False}), "one_side")


if __name__ == "__main__":
    unittest.main()
