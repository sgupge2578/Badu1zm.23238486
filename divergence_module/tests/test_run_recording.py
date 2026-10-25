"""
test_run_recording.py
=====================
experiments/decomposer_v2/run.py の呼び出しの記録（calls.json）に，送信した system・user プロンプトの
全文が保存されることを確かめる。LLM は呼ばず，.env も読まない（設定とクライアントを差し替える）。

divergence_module/ から実行する:
    .venv/bin/python -m unittest discover -s tests -v
"""

import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "experiments", "decomposer_v2"))

from config import AppConfig  # noqa: E402
import llm_client  # noqa: E402
import main as main_mod  # noqa: E402
import run  # noqa: E402

S1 = "手作り・栄養への納得感を守りたい一方、仕事後の限られた時間で送迎・調理・片付けをこなさねばならない。"


class _Resp:
    def __init__(self, content):
        self.choices = [type("C", (), {"message": type("M", (), {"content": content})()})()]
        self.model = "fake-model-2026"
        self.id = "resp-1"
        self.usage = None


class FakeInner:
    """create() の引数を記録し，用意した応答を順に返す。"""

    def __init__(self, responses):
        self.responses = list(responses)
        self.sent = []
        self.chat = self
        self.completions = self

    def create(self, **kwargs):
        self.sent.append(kwargs)
        return _Resp(json.dumps(self.responses.pop(0), ensure_ascii=False))


def _sp(sid):
    return {"subproblem_id": sid, "subproblem_type": "regular", "name": "n" + sid, "description": "d",
            "problem": {"content": "c", "quotes": ["自炊負担が増え"]},
            "objective": {"content": "c", "quotes": ["食事づくり"]},
            "contradiction": {"quotes": [S1]}, "goal_elements": ["G1"], "scope_in": ["x"],
            "scope_out": [], "overlaps": [], "ir_evidence": [], "search_intent": "s",
            "constraints": [], "decomposition_axis": "ax"}


GOALS = {"objective_elements": [{"id": "G1", "content": "食事をつくる", "conditions": [],
                                 "quotes": ["食事づくり"]}]}
DECOMP = {"patterns": [{"subproblems": [_sp("SP-001"), _sp("SP-002")]} for _ in range(3)]}


class RecordingClientTest(unittest.TestCase):

    def test_records_full_prompts(self):
        inner = FakeInner([{"ok": 1}])
        rc = run.RecordingClient(inner)
        rc.chat.completions.create(model="m", messages=[{"role": "system", "content": "システム全文"},
                                                        {"role": "user", "content": "ユーザー全文\n2行目"}])
        rec = rc.calls[0]
        self.assertEqual(rec["system"], "システム全文")
        self.assertEqual(rec["user"], "ユーザー全文\n2行目")
        self.assertEqual((rec["system_chars"], rec["user_chars"]), (len("システム全文"), len("ユーザー全文\n2行目")))
        self.assertTrue(rec["ok"])

    def test_records_prompts_of_failed_call(self):
        class Broken:
            def __init__(self):
                self.chat = self
                self.completions = self

            def create(self, **kwargs):
                raise RuntimeError("接続できない")

        rc = run.RecordingClient(Broken())
        with self.assertRaises(RuntimeError):
            rc.chat.completions.create(model="m", messages=[{"role": "system", "content": "s"},
                                                            {"role": "user", "content": "u"}])
        self.assertEqual((rc.calls[0]["system"], rc.calls[0]["user"], rc.calls[0]["ok"]), ("s", "u", False))


class RunTrialTest(unittest.TestCase):
    """run_trial() を第2版で最後まで動かし，calls.json に送信したプロンプトと同じ全文が残るかを確かめる。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = (run.RUNS, main_mod.build_client, main_mod.load_config, llm_client.build_client)
        self.inner = FakeInner([GOALS, DECOMP])
        run.RUNS = self.tmp.name
        main_mod.load_config = lambda: AppConfig(api_key="dummy", model="fake", temperature=None)
        llm_client.build_client = lambda config: self.inner
        self.cwd = os.getcwd()
        os.chdir(ROOT)

    def tearDown(self):
        run.RUNS, main_mod.build_client, main_mod.load_config, llm_client.build_client = self.saved
        os.chdir(self.cwd)
        self.tmp.cleanup()

    def test_calls_json_has_full_prompts(self):
        trial = run.run_trial("v2", ["--decomposition-prompt", "v2", "--v2-disable", "IRW"], 1)
        self.assertTrue(trial["ok"], trial)
        with open(os.path.join(self.tmp.name, "v2", "run1", "calls.json"), encoding="utf-8") as f:
            calls = json.load(f)["calls"]
        self.assertEqual(len(calls), 2)
        for rec, sent in zip(calls, self.inner.sent):
            self.assertEqual(rec["system"], sent["messages"][0]["content"])
            self.assertEqual(rec["user"], sent["messages"][1]["content"])
            self.assertEqual(rec["user_chars"], len(rec["user"]))
        self.assertIn("目標の要素の取り出しだけ", calls[0]["user"])
        self.assertIn("# 目標の要素（objective から取り出したもの）", calls[1]["user"])


if __name__ == "__main__":
    unittest.main()
