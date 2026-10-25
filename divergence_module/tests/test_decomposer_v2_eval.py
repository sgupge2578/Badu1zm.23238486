"""
test_decomposer_v2_eval.py
==========================
問題分割の第1版・第2版の比較（experiments/decomposer_v2/）の判定と集計の処理を，
合成データだけで確かめる最小限のテスト（本実験の生成結果は使わない）。

divergence_module/ から実行する:
    .venv/bin/python -m unittest discover -s tests -v

LLM は呼ばない。分割は決まった JSON を返す偽のクライアントで作り，判定も規則で答える偽のクライアントで行う。
"""

import csv
import json
import os
import re
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
EXP = os.path.join(ROOT, "experiments", "decomposer_v2")
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, EXP)

from config import AppConfig  # noqa: E402
from models import ObjectiveCard  # noqa: E402
from output_writer import write_decomposition  # noqa: E402
import problem_decomposer as v1  # noqa: E402
import problem_decomposer_v2 as v2  # noqa: E402
import evalcommon as ec  # noqa: E402
import judge  # noqa: E402
import analyze  # noqa: E402
import sample_human  # noqa: E402
import kappa  # noqa: E402

CARD = ObjectiveCard(
    target_user="地方の図書館の司書",
    problem="蔵書の点検に手間がかかり，利用者の相談に応じる余裕がない。",
    contradiction="点検の正確さを保ちたい一方，人手が足りない。点検を省くと誤配架が増える。",
    objective="蔵書の所在が正しく記録され，相談の窓口が開いている体制。",
    value="利用者が本を探しやすくなる。",
    background="司書は2名で，開館中は窓口対応が続く。",
)
S1 = "点検の正確さを保ちたい一方，人手が足りない。"


class _Resp:
    def __init__(self, content, model="fake"):
        self.choices = [type("C", (), {"message": type("M", (), {"content": content})()})()]
        self.model = model


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.chat = self
        self.completions = self

    def create(self, **kwargs):
        return _Resp(json.dumps(self.responses.pop(0), ensure_ascii=False))


def _sp(sid, scope_in, **kw):
    d = {"subproblem_id": sid, "name": "名前" + sid[-1], "description": "説明" + sid[-1],
         "problem": {"content": "点検の手間", "quotes": ["蔵書の点検に手間がかかり"]},
         "objective": {"content": "記録", "quotes": ["蔵書の所在が正しく記録され"]},
         "contradiction": {"content": "", "quotes": []},
         "goal_elements": ["G1"], "scope_in": scope_in, "scope_out": [],
         "ir_evidence": [{"ir_item": "problem", "quote": "利用者の相談"}],
         "linked_ir_items": ["problem", "objective"],
         "search_intent": "s", "constraints": ["司書は2名"], "decomposition_axis": "ax"}
    d.update(kw)
    return d


V1_RESP = {
    "ir_analysis": {"objective_elements": [
        {"id": "G1", "element": "蔵書の所在の記録", "quote": "蔵書の所在が正しく記録され"},
        {"id": "G2", "element": "相談の窓口", "quote": "相談の窓口が開いている"}]},
    "patterns": [
        {"pattern_id": "DP-001", "pattern_name": "a", "viewpoint": "a", "reason": "r",
         "viewpoint_evidence": ["人手が足りない"],
         "subproblems": [
             _sp("SP-001", ["点検の手順", "記録の方法"],
                 scope_out=[{"content": "相談対応", "subproblem_ids": ["SP-002"]}]),
             _sp("SP-002", ["相談対応"], goal_elements=["G2"])]},
        {"pattern_id": "DP-002", "pattern_name": "b", "viewpoint": "b", "reason": "r",
         "subproblems": [
             _sp("SP-003", ["点検の手順", "記録の方法"],
                 contradiction={"content": "c", "quotes": ["人手が足りない"]}),
             _sp("SP-004", ["HOLD 窓口"], goal_elements=["G2"])]},
    ],
}
V2_GOALS = {"objective_elements": [
    {"id": "G1", "content": "蔵書の所在を記録する", "conditions": ["正しく"], "quotes": ["蔵書の所在が正しく記録され"]},
    {"id": "G2", "content": "相談の窓口を開く", "conditions": [], "quotes": ["相談の窓口が開いている"]},
    {"id": "G3", "content": "正しく", "conditions": [], "quotes": ["正しく"]}]}
V2_RESP = {
    "patterns": [
        {"division_basis": "b", "difference_from_others": "d",
         "viewpoint_evidence": [{"ir_item": "contradiction", "quote": "人手が足りない"}],
         "subproblems": [
             _sp("A", ["点検の手順"], subproblem_type="regular", contradiction={"quotes": [S1]}),
             _sp("B", ["相談対応"], subproblem_type="regular", goal_elements=["G2", "G3"]),
             _sp("C", ["点検と相談の両立"], subproblem_type="integration", related_subproblem_ids=["A", "B"],
                 contradiction={"quotes": [S1]})]},
        {"subproblems": [
            _sp("D", ["INVALID 記録"], subproblem_type="regular", goal_elements=["G1", "G2", "G3"]),
            _sp("E", ["窓口の時間"], subproblem_type="regular")]},
    ]}


def _cfg():
    return AppConfig(api_key="dummy", model="fake", temperature=0.7)


def make_runs(tmp):
    """合成の分割結果を runs/v1/run1, runs/v2/run1 に保存し，失敗した試行 v2/run2 も作る。"""
    r1 = v1.decompose_problem(CARD, FakeClient([V1_RESP]), _cfg(), 2, "subir")
    r2 = v2.decompose_problem_v2(CARD, FakeClient([V2_GOALS, V2_RESP]), _cfg(), 2, v2.V2Flags(irw=False))
    runs = os.path.join(tmp, "runs")
    for ver, r in (("v1", r1), ("v2", r2)):
        d = os.path.join(runs, ver, "run1")
        os.makedirs(d)
        write_decomposition(r, os.path.join(d, "problem_decomposition.json"),
                            os.path.join(d, "problem_decomposition.md"))
    d = os.path.join(runs, "v2", "run2")
    os.makedirs(d)
    with open(os.path.join(d, "failed.json"), "w", encoding="utf-8") as f:
        json.dump({"version": "v2", "run": 2, "ok": False}, f)
    return runs


class FakeJudge:
    """判定の入力の内容から，規則で答える偽の判定者。HOLD は回ごとに違うラベル，INVALID は選択肢外を返す。"""

    def __init__(self):
        self.chat = self
        self.completions = self
        self.seen = {}
        self.n = 0

    def create(self, **kwargs):
        self.n += 1
        user = kwargs["messages"][1]["content"]
        # A・B の入れ替えに左右されないよう，行の集合で同じ入力かを見分ける
        key = frozenset(user.splitlines())
        k = self.seen.get(key, 0)
        self.seen[key] = k + 1
        if "要素に分けたもののうちの1つ" in user:
            content = re.search(r"- 内容: (.*)", user).group(1)
            if "記録" in content or "窓口" in content:
                out = {"label": "target", "evidence": content, "reason": "r"}
            else:
                out = {"label": "condition_only", "evidence": "存在しない文字列", "reason": "r"}
        elif "## 記録された内容" in user:
            out = {"a_handles": True, "b_handles": True, "evidence_a": "", "evidence_b": "", "reason": "r"}
        elif "## A の扱うこと" in user:
            a = user.split("## A の扱うこと")[1].split("## B の扱うこと")[0].strip()
            b = user.split("## B の扱うこと")[1].split("# 判定の基準")[0].strip()
            if "HOLD" in user:
                out = {"label": ["partial", "different", "almost_same"][k % 3], "common": []}
            elif "INVALID" in user:
                out = {"label": "bad", "common": []}
            elif a == b:
                out = {"label": "almost_same", "common": [{"a": a[2:].split("\n")[0], "b": b[2:].split("\n")[0]}]}
            elif "窓口" in a + b and "相談" in a + b:
                out = {"label": "partial", "common": []}
            else:
                out = {"label": "different", "common": []}
        else:
            out = {"label": "part", "missing": "蔵書の点検", "reason": "r"}
        return _Resp(json.dumps(out, ensure_ascii=False), model="fake-judge")


class EvalPipeline(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.runs_dir = make_runs(cls.tmp.name)
        cls.judg = os.path.join(cls.tmp.name, "judgments")
        cls.runs, cls.failed = ec.load_runs(cls.runs_dir)
        cls.items = ec.build_items(cls.runs, CARD)
        cls.prompts = ec.load_prompts()
        cls.fake = FakeJudge()
        cls.n_judged = judge.run(cls.items, cls.prompts, cls.fake, "fake-judge", cls.judg, repeats=3, workers=1)
        cls.reps = ec.representative(cls.items, ec.load_judgments(cls.judg))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_runs_and_failed(self):
        self.assertEqual([(r["version"], r["run"]) for r in self.runs], [("v1", "run1"), ("v2", "run1")])
        self.assertEqual(len(self.failed), 1)

    def test_items(self):
        self.assertEqual(len(self.items["J1"]), 5)          # v1 2 要素 + v2 3 要素
        self.assertEqual(len(self.items["J2"]), 1)          # v1 の scope_out の ID 付き 1 件，v2 は overlaps なし
        self.assertEqual(len(self.items["J3"]), 4 + 4)      # 2×2 の組（v2 は統合課題を除く）
        self.assertEqual(sum(1 for it in self.items["J4"] if it["meta"]["integration"]), 1)

    def test_prompts_are_blinded(self):
        for j in ec.JUDGES:
            for it in self.items[j]:
                if not ec.judgeable(it):
                    continue
                for swapped in (False, True):
                    system, user, _ = ec.render(it, self.prompts, swapped)
                    for word in ("v1", "v2", "SP-", "DP-", "scope_out", "overlaps", "run1", "subir",
                                 "integration", "達成条件"):
                        self.assertNotIn(word, system + user, f"{word} in {it['item_id']}")

    def test_three_reps_and_resume(self):
        n_items = sum(1 for j in ec.JUDGES for it in self.items[j] if ec.judgeable(it))
        self.assertEqual(self.n_judged, 3 * n_items)
        again = judge.run(self.items, self.prompts, self.fake, "fake-judge", self.judg, repeats=3, workers=1)
        self.assertEqual(again, 0)

    def test_invalid_label_is_retried_and_recorded(self):
        recs = ec.load_judgments(self.judg)
        inv = [r for it, rr in recs.items() for r in rr.values() if r["label"] == ec.INVALID]
        self.assertTrue(inv)
        self.assertTrue(all(r["attempts"] == 3 for r in inv))
        self.assertTrue(all(r["response_model"] == "fake-judge" for rr in recs.values() for r in rr.values()))

    def test_majority_and_agreement(self):
        self.assertEqual(ec.majority(["a", "a", "b"]), ("a", "confirmed"))
        self.assertEqual(ec.majority(["a", "b", "c"]), (None, "hold"))
        self.assertEqual(ec.majority([ec.INVALID, ec.INVALID, "a"]), (None, "hold"))
        self.assertEqual(ec.majority([ec.INVALID, "a", "a"]), ("a", "confirmed"))
        self.assertEqual(ec.agreement(["a", "a", "a"]), (True, 1.0))
        self.assertEqual(ec.agreement([ec.INVALID] * 3), (False, 0.0))
        self.assertAlmostEqual(ec.agreement(["a", "a", "b"])[1], 1 / 3)

    def test_evidence_check(self):
        recs = ec.load_judgments(self.judg)
        j1 = [r for rr in recs.values() for r in rr.values() if r["judge"] == "J1"]
        ng = [r for r in j1 if r["evidence"]["ng"]]
        ok = [r for r in j1 if r["evidence"]["total"] and not r["evidence"]["ng"]]
        self.assertEqual(len(ng), 3)   # 「正しく」の要素だけ根拠が入力にない
        self.assertTrue(ok)

    def test_q3_classes(self):
        cls = analyze.q3_classify(self.items["J3"], self.reps)
        got = {k: x["class"] for k, x in cls.items()}
        self.assertEqual(got["v1|run1|SP-001"], "あり")
        self.assertEqual(got["v1|run1|SP-003"], "あり")
        self.assertEqual(got["v1|run1|SP-002"], "判定不能")   # different と判定保留
        self.assertEqual(got["v1|run1|SP-004"], "判定不能")
        self.assertEqual(got["v2|run1|SP-004"], "判定不能")   # 無効が残る組は「なし」にしない
        self.assertEqual(got["v2|run1|SP-005"], "なし")
        self.assertNotIn("v2|run1|SP-003", got)               # 統合課題は組にしない

    def test_analyze_and_markdown(self):
        res = analyze.analyze(self.runs_dir, self.judg, CARD)
        self.assertEqual(res["Q2"]["v2"]["records"], 0)
        self.assertEqual(res["Q2"]["v1"]["both"], 1)
        q3 = res["Q3"]["v1"]
        self.assertEqual((q3["あり"], q3["なし"], q3["判定不能"]), (2, 0, 2))
        self.assertEqual(res["Q3"]["v2"]["pattern_pairs"]["DP-001-DP-002"]["pairs"], 4)
        self.assertEqual(res["Q4"]["v2|integration"]["items"], 1)
        self.assertEqual(res["Q4"]["v2|regular"]["items"], 4)
        self.assertEqual(res["per_run"]["v2|run1"]["Q6"]["ng"], [])
        self.assertEqual(len(res["per_run"]["v1|run1"]["Q6"]["ng"]), 1)   # 文の途中の引用
        self.assertEqual(res["per_run"]["v2|run1"]["Q7"]["ok"], res["per_run"]["v2|run1"]["Q7"]["total"])
        md = analyze.to_markdown(res)
        self.assertIn("評価対象なし", md)
        self.assertIn("| 1（G3「正しく」） |", md)

    def test_sampling(self):
        a = sample_human.sample(self.items, self.reps, seed=ec.SEED)
        b = sample_human.sample(self.items, self.reps, seed=ec.SEED)
        self.assertEqual([c["item"]["item_id"] for c in a], [c["item"]["item_id"] for c in b])
        ids = [c["item"]["item_id"] for c in a]
        self.assertEqual(len(ids), len(set(ids)))
        holds = [c for c in a if c["how"] == "判定保留（別枠）"]
        expected_holds = [it["item_id"] for j in ("J1", "J2", "J3") for it in self.items[j]
                          if self.reps.get(it["item_id"], {}).get("status") == "hold"]
        self.assertEqual(sorted(c["item"]["item_id"] for c in holds), sorted(expected_holds))
        self.assertFalse(any(c["item"]["meta"].get("integration") for c in a))
        self.assertEqual(sample_human.quotas("J1", {"condition_only": 1, "target": 4}),
                         {"target": 3, "condition_only": 2})
        self.assertEqual(sample_human.quotas("J2", {"both": 2, "other": 2}), {"both": 3, "other": 2})
        with tempfile.TemporaryDirectory() as tmp:
            sample_human.write_files(a, self.reps, self.prompts, tmp)
            with open(os.path.join(tmp, "human_check.csv"), encoding="utf-8-sig") as f:
                text = f.read()
            for word in ("v1", "v2", "confirmed", "hold", "SP-", "DP-", "run1"):
                self.assertNotIn(word, text)
            with open(os.path.join(tmp, "human_check_key.csv"), encoding="utf-8-sig") as f:
                key = list(csv.DictReader(f))
            self.assertEqual(len(key), len(a))


class Kappa(unittest.TestCase):

    def test_kappa_and_confusion(self):
        labels = ["x", "y"]
        pairs = [("x", "x"), ("x", "x"), ("y", "y"), ("y", "x")]
        # po = 0.75, pe = 0.5*0.75 + 0.5*0.25 = 0.5 → κ = 0.5
        self.assertAlmostEqual(kappa.cohen_kappa(pairs, labels), 0.5)
        self.assertEqual(kappa.confusion(pairs, labels), {"x": {"x": 2, "y": 0}, "y": {"x": 1, "y": 1}})
        self.assertIsNone(kappa.cohen_kappa([("x", "x")] * 3, labels))

    def test_compute_from_csv_rows(self):
        human = [{"check_id": "H1", "judge": "J1", "human_label": "target"},
                 {"check_id": "H2", "judge": "J1", "human_label": "条件・様子だけ"},
                 {"check_id": "H3", "judge": "J1", "human_label": "target"},
                 {"check_id": "H4", "judge": "J2", "human_label": "片方だけで扱う"},
                 {"check_id": "H5", "judge": "J3", "human_label": ""}]
        key = [{"check_id": "H1", "llm_status": "confirmed", "llm_label": "target"},
               {"check_id": "H2", "llm_status": "confirmed", "llm_label": "target"},
               {"check_id": "H3", "llm_status": "hold", "llm_label": ""},
               {"check_id": "H4", "llm_status": "confirmed", "llm_label": "one_side"},
               {"check_id": "H5", "llm_status": "confirmed", "llm_label": "partial"}]
        res = kappa.compute(human, key)
        self.assertEqual(res["J1"]["n"], 2)
        self.assertAlmostEqual(res["J1"]["agreement"], 0.5)
        self.assertEqual(res["J1"]["hold_human"]["target"], 1)
        self.assertEqual(res["J1"]["confusion"]["condition_only"]["target"], 1)
        self.assertEqual(res["J2"]["agreement"], 1.0)
        self.assertEqual(res["J3"]["blank"], 1)
        with self.assertRaises(ValueError):
            kappa.normalize("J1", "どちらでもない")


if __name__ == "__main__":
    unittest.main()
