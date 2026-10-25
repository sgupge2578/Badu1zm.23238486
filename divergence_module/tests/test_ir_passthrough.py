"""
test_ir_passthrough.py
======================
問題分割第2版の IRW（設計の中心となる考え方 15，案B）のテスト。

divergence_module/ から実行する:
    .venv/bin/python -m unittest discover -s tests -v

LLM は呼ばず，.env も読まない。IR は架空のもの（IR_1215 とは別の分野）を使い，
LLM の応答は決まった JSON（または文字列）を返す偽のクライアントで置き換える。
提出済みの第2版の再現の確認（ReproduceSubmitted）だけは，保存済みの記録と IR_1215 を読む。
確かめること:
  1. 照合（compare_ir）: 一字一句の一致・型・配列の順番・追加してよい項目・重複したキー・キーの順番
  2. 呼び出し 1・2 の流れ: 照合・再試行・上限でのエラー・記録（生の出力・finish_reason）
  3. プロンプト: 入力IR が JSON のまま入る・出力スキーマの外側・IR_1215 の語が入らない
  4. 後処理: ID の振り直し・linked_ir_items・validation・divergence_log。既存の項目を変えない
     C5 の文の一覧は，呼び出し 2 の前にコードが objective_card.contradiction_sentences として IR に入れる
  5. 保存: IR（v2）・照合の記録・md。元の IR ファイルを変えない。IR（v2）を読み込める
  6. IRW を無効にすれば，提出済みの第2版・C7 の実行と同じプロンプトになる
  7. 設定 IR_COPY_MAX_RETRIES
"""

import contextlib
import copy
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))

import config as config_mod  # noqa: E402
from config import AppConfig  # noqa: E402
from ir_loader import load_and_select, normalize_objective_card  # noqa: E402
import ir_passthrough as irp  # noqa: E402
import main as main_mod  # noqa: E402
from output_writer import write_decomposition_markdown  # noqa: E402
from pattern_selector import select_pattern  # noqa: E402
import problem_decomposer_v2 as v2  # noqa: E402
from problem_decomposer_v2 import V2Flags  # noqa: E402
from test_decomposer_v2 import IR_1215_TERMS  # noqa: E402

# --------------------------------------------------------------------------- #
# 架空の IR と応答
# --------------------------------------------------------------------------- #
S1 = "点検の正確さを保ちたい一方、人手が足りない。"
S2 = "点検を省くと誤配架が増える。"


def fake_ir():
    """架空の IR。写し間違いが起きやすい値（全角の記号・空の配列・整数・真偽値・null）を含める。"""
    return {
        "session_id": "session-test-01",
        "revision": 3,
        "stage": "evidence",
        "objective_card": {
            "target_user": "地方の図書館の司書（2名体制）",
            "target_user_root_explanation": ["窓口と点検を2名で回している（[1]）。"],
            "problem": "蔵書の点検に手間がかかり、利用者の相談に応じる余裕がない。閉館後の作業が長引いている。",
            "problem_root_explanation": ["点検は閉館後に行い、1回あたり2〜3時間かかる（[2]）。",
                                         "相談の予約を断る日がある（[3]）。"],
            "contradiction": S1 + S2,
            "contradiction_root_explanation": ["誤配架が見つかると利用者からの問い合わせが増える（[4]）。"],
            "objective": "蔵書の所在が正しく記録され、相談の窓口が開館中は開いている状態。",
            "objective_root_explanation": ["点検の手順が決まっていた月は窓口を閉めずに済んだ（[5]）。"],
            "value": "利用者が本を探しやすくなり、司書の残業が減る。",
            "value_root_explanation": ["残業が減った月は相談の受付件数が増えた（[6]）。"],
            "background": "司書は2名で、開館中は窓口対応が続く。点検は月1回行う。",
            "extras": ["開館は9〜17時", "点検は月1回"],
            "quality": {"is_consistent": True, "issues": [], "needs_clarification": False, "score": 0.5},
            "refs": [],
        },
        "log": {"reason_codes": [], "ask_back": [], "saved_at": "2026-01-02T03:04:05.000000Z", "note": None},
        "refs": [{"type": "upload", "note": "テスト用のファイル"}],
    }


ELEMENTS = [
    {"id": "G1", "content": "蔵書の所在を記録する", "conditions": ["正しく"],
     "quotes": ["蔵書の所在が正しく記録され"]},
    {"id": "G2", "content": "相談の窓口を開いておく", "conditions": ["開館中は"],
     "quotes": ["相談の窓口が開館中は開いている状態"]},
]


def v1_of(ir):
    out = copy.deepcopy(ir)
    out["objective_card"]["objective_elements"] = copy.deepcopy(ELEMENTS)
    return out


def _sp(sid, goals):
    return {"subproblem_id": sid, "subproblem_type": "regular", "name": "n" + sid, "description": "d",
            "problem": {"content": "c", "quotes": ["蔵書の点検に手間がかかり"]},
            "objective": {"content": "c", "quotes": ["蔵書の所在が正しく記録され"]},
            "contradiction": {"quotes": [S1]}, "contradiction_note": "",
            "goal_elements": goals, "related_subproblem_ids": [], "scope_in": ["x"],
            "scope_out": ["扱わないこと"], "overlaps": [],
            "ir_evidence": [{"ir_item": "problem", "quote": "閉館後の作業が長引いている"}],
            "search_intent": "s", "constraints": [], "decomposition_axis": "ax"}


def decomposition_output():
    """呼び出し 2 が problem_decomposition に書く中身（LLM が書く項目だけ）。ID はパターンごとに 1 から。"""
    return {"patterns": [
        {"pattern_id": f"DP-00{i}", "pattern_name": "p", "viewpoint": "v",
         "viewpoint_evidence": [{"ir_item": "problem", "quote": "蔵書の点検に手間がかかり"}],
         "reason": "r", "division_basis": "b", "difference_from_others": "d",
         "subproblems": [_sp("SP-001", ["G1"]), _sp("SP-002", ["G2"])]}
        for i in (1, 2, 3)]}


def with_sentences(v1):
    """呼び出し 2 に渡す IR（呼び出し 1 の出力に，コードが文の一覧を足したもの）。"""
    return v2.with_contradiction_sentences(v1, [S1, S2])


def v2_of(v1):
    out = with_sentences(v1)
    out["problem_decomposition"] = decomposition_output()
    return out


class _Msg:
    def __init__(self, content):
        self.content = content


class _Choice:
    def __init__(self, content, finish_reason):
        self.message = _Msg(content)
        self.finish_reason = finish_reason


class _Resp:
    def __init__(self, content, finish_reason):
        self.choices = [_Choice(content, finish_reason)]
        self.model = "fake-model-2026"
        self.usage = None


class FakeClient:
    """create() の引数を記録し，用意した応答を順に返す。dict は JSON に，文字列はそのまま返す。

    (応答, finish_reason) の組も受け付ける。
    """

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.chat = self
        self.completions = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        item = self.responses.pop(0)
        content, reason = item if isinstance(item, tuple) else (item, "stop")
        if not isinstance(content, str):
            content = json.dumps(content, ensure_ascii=False, indent=2)
        return _Resp(content, reason)


def _config(**kw):
    return AppConfig(api_key="dummy", model="fake-model", temperature=None, **kw)


def _card(ir):
    return normalize_objective_card(ir["objective_card"])


def _decompose(responses, ir=None, config=None, flags=None):
    ir = ir if ir is not None else fake_ir()
    client = FakeClient(responses)
    copy_check = {}
    result = v2.decompose_problem_v2(_card(ir), client, config or _config(), 3,
                                     flags or V2Flags(), ir_record=ir, copy_check=copy_check)
    return result, client, copy_check


def _ok_responses(ir=None):
    ir = ir if ir is not None else fake_ir()
    v1 = v1_of(ir)
    return [v1, v2_of(v1)]


GOALS_AT = [("objective_card", "objective_elements")]


def _kinds(check):
    return sorted((m["path"], m["kind"]) for m in check["mismatches"])


# --------------------------------------------------------------------------- #
# 1. 照合
# --------------------------------------------------------------------------- #
class CompareIR(unittest.TestCase):

    def test_identical(self):
        check = irp.compare_ir(fake_ir(), fake_ir(), [])
        self.assertTrue(check["copy_ok"])
        self.assertEqual((check["mismatches"], check["info"]), ([], []))

    def test_string_must_match_exactly(self):
        out = fake_ir()
        out["objective_card"]["extras"][0] = "開館は9~17時"  # 全角「〜」を半角「~」に
        out["objective_card"]["problem"] += " "  # 末尾の空白
        check = irp.compare_ir(fake_ir(), out, [])
        self.assertFalse(check["copy_ok"])
        self.assertEqual(_kinds(check), [("objective_card.extras[0]", "changed"),
                                         ("objective_card.problem", "changed")])
        m = [m for m in check["mismatches"] if m["path"] == "objective_card.extras[0]"][0]
        self.assertEqual((m["expected"], m["actual"]), ("開館は9〜17時", "開館は9~17時"))

    def test_missing_and_extra_keys(self):
        out = fake_ir()
        del out["log"]["saved_at"]
        out["memo"] = "追加してはいけない項目"
        check = irp.compare_ir(fake_ir(), out, [])
        self.assertEqual(_kinds(check), [("log.saved_at", "missing"), ("memo", "extra")])

    def test_allowed_addition(self):
        out = v1_of(fake_ir())
        check = irp.compare_ir(fake_ir(), out, GOALS_AT)
        self.assertTrue(check["copy_ok"])
        self.assertEqual(check["additions_present"], ["objective_card.objective_elements"])

    def test_addition_missing_or_misplaced(self):
        check = irp.compare_ir(fake_ir(), fake_ir(), GOALS_AT)
        self.assertEqual(_kinds(check), [("objective_card.objective_elements", "addition_missing")])
        out = fake_ir()
        out["objective_elements"] = ELEMENTS  # 同じ名前でも，許していない位置への追加
        check = irp.compare_ir(fake_ir(), out, GOALS_AT)
        self.assertEqual(_kinds(check), [("objective_card.objective_elements", "addition_missing"),
                                         ("objective_elements", "extra")])

    def test_array_order_and_length(self):
        out = fake_ir()
        expl = out["objective_card"]["problem_root_explanation"]
        expl.reverse()
        check = irp.compare_ir(fake_ir(), out, [])
        self.assertEqual(_kinds(check), [("objective_card.problem_root_explanation[0]", "changed"),
                                         ("objective_card.problem_root_explanation[1]", "changed")])
        out = fake_ir()
        out["objective_card"]["problem_root_explanation"].pop()
        out["refs"].append({"type": "x"})
        check = irp.compare_ir(fake_ir(), out, [])
        self.assertEqual(_kinds(check), [("objective_card.problem_root_explanation[1]", "missing"),
                                         ("refs[1]", "extra")])

    def test_json_types_are_strict(self):
        out = fake_ir()
        out["revision"] = 3.0
        out["objective_card"]["quality"]["is_consistent"] = 1
        out["log"]["note"] = ""
        check = irp.compare_ir(fake_ir(), out, [])
        self.assertEqual(_kinds(check), [("log.note", "type"), ("objective_card.quality.is_consistent", "type"),
                                         ("revision", "type")])

    def test_key_order_is_recorded_but_not_a_mismatch(self):
        exp = fake_ir()
        out = {k: exp[k] for k in reversed(list(exp))}
        check = irp.compare_ir(exp, out, [])
        self.assertTrue(check["copy_ok"])
        self.assertEqual(check["info"][0]["kind"], "key_order_changed")
        self.assertEqual(check["info"][0]["path"], "（全体）")

    def test_duplicate_key(self):
        text = json.dumps(fake_ir(), ensure_ascii=False)
        text = text.replace('"stage": "evidence"', '"stage": "evidence", "stage": "divergence"')
        out = irp.load_json_strict(text)
        check = irp.compare_ir(fake_ir(), out, [])
        self.assertIn(("stage", "duplicate_key"), _kinds(check))
        dup = [m for m in check["mismatches"] if m["kind"] == "duplicate_key"][0]
        self.assertEqual(dup["actual"], ["evidence", "divergence"])
        self.assertEqual(type(irp.to_plain(out)), dict)


# --------------------------------------------------------------------------- #
# 2. 呼び出し 1・2 の流れ
# --------------------------------------------------------------------------- #
class CallFlow(unittest.TestCase):

    def test_two_calls_and_input_is_not_changed(self):
        ir = fake_ir()
        before = copy.deepcopy(ir)
        result, client, check = _decompose(_ok_responses(ir), ir=ir)
        self.assertEqual(len(client.calls), 2)
        self.assertEqual(ir, before)  # 渡した IR は変えない
        self.assertEqual(result.ir_record["objective_card"]["objective_elements"], ELEMENTS)
        self.assertEqual([c["process"] for c in check["calls"]],
                         [v2.PROCESS_GOALS, v2.PROCESS_DECOMPOSITION])
        for call in check["calls"]:
            self.assertEqual((call["ok"], call["success_attempt"], len(call["attempts"])), (True, 1, 1))
            tries = call["attempts"][0]["json_tries"]
            self.assertEqual(tries[0]["finish_reason"], "stop")
            self.assertEqual(tries[0]["response_model"], "fake-model-2026")
            self.assertTrue(tries[0]["raw"].startswith("{"))
        self.assertEqual(check["ir_copy_max_retries"], 2)

    def test_retry_until_copy_matches(self):
        ir = fake_ir()
        bad = v1_of(ir)
        bad["objective_card"]["problem"] = "蔵書の点検に手間がかかる。"  # 要約してしまった
        good = _ok_responses(ir)
        result, client, check = _decompose([bad] + good, ir=ir)
        self.assertEqual(len(client.calls), 3)
        # 再試行では同じプロンプトをそのまま送る
        self.assertEqual(client.calls[0]["messages"], client.calls[1]["messages"])
        call1 = check["calls"][0]
        self.assertEqual((call1["success_attempt"], len(call1["attempts"])), (2, 2))
        first = call1["attempts"][0]
        self.assertFalse(first["copy_ok"])
        self.assertEqual(_kinds(first), [("objective_card.problem", "changed")])
        self.assertIn("蔵書の点検に手間がかかる。", first["json_tries"][0]["raw"])
        entry = result.ir_record["divergence_log"][0]
        self.assertEqual((entry["attempts"], entry["success_attempt"]), (2, 2))

    def test_error_when_copy_never_matches(self):
        ir = fake_ir()
        bad = v1_of(ir)
        bad["stage"] = "divergence"
        client_copy_check = {}
        with self.assertRaises(v2.ProblemDecompositionError) as cm:
            v2.decompose_problem_v2(_card(ir), FakeClient([bad, bad]), _config(ir_copy_max_retries=1), 3,
                                    V2Flags(), ir_record=ir, copy_check=client_copy_check)
        self.assertIn("一字一句写せませんでした", str(cm.exception))
        call1 = client_copy_check["calls"][0]
        self.assertEqual((call1["ok"], call1["success_attempt"], len(call1["attempts"])), (False, None, 2))
        self.assertEqual(_kinds(call1["attempts"][1]), [("stage", "changed")])

    def test_json_retry_is_separate_and_finish_reason_is_kept(self):
        ir = fake_ir()
        cut = json.dumps(v1_of(ir), ensure_ascii=False)[:200]  # 途中で切れた出力
        responses = [(cut, "length")] + _ok_responses(ir)
        _, client, check = _decompose(responses, ir=ir, config=_config(ir_copy_max_retries=0))
        call1 = check["calls"][0]
        self.assertEqual(len(call1["attempts"]), 1)  # 照合の試行は 1 回
        tries = call1["attempts"][0]["json_tries"]
        self.assertEqual([t["json_ok"] for t in tries], [False, True])
        self.assertEqual(tries[0]["finish_reason"], "length")
        self.assertIn("有効な JSON として解析できませんでした", client.calls[1]["messages"][1]["content"])

    def test_copy_error_in_second_call(self):
        ir = fake_ir()
        v1 = v1_of(ir)
        bad = v2_of(v1)
        del bad["objective_card"]["objective_elements"][1]  # 1 回目の出力の写し間違い
        check = {}
        with self.assertRaises(v2.ProblemDecompositionError) as cm:
            v2.decompose_problem_v2(_card(ir), FakeClient([v1, bad]), _config(ir_copy_max_retries=0), 3,
                                    V2Flags(), ir_record=ir, copy_check=check)
        self.assertIn("問題分割AIエージェントの実行に失敗しました", str(cm.exception))
        self.assertTrue(check["calls"][0]["ok"])
        self.assertEqual(_kinds(check["calls"][1]["attempts"][0]),
                         [("objective_card.objective_elements[1]", "missing")])

    def test_invalid_inputs(self):
        ir = fake_ir()
        with self.assertRaises(v2.ProblemDecompositionError):
            v2.decompose_problem_v2(_card(ir), FakeClient([]), _config(), 3, V2Flags(c1a=False),
                                    ir_record=ir)
        with self.assertRaises(v2.ProblemDecompositionError):
            v2.decompose_problem_v2(_card(ir), FakeClient([]), _config(), 3, V2Flags())
        with self.assertRaises(v2.ProblemDecompositionError):
            done = v1_of(ir)
            v2.decompose_problem_v2(_card(ir), FakeClient([]), _config(), 3, V2Flags(), ir_record=done)


# --------------------------------------------------------------------------- #
# 3. プロンプト
# --------------------------------------------------------------------------- #
class Prompts(unittest.TestCase):

    def _users(self):
        ir = fake_ir()
        _, client, _ = _decompose(_ok_responses(ir), ir=ir)
        return ir, [c["messages"][1]["content"] for c in client.calls]

    def test_ir_is_passed_as_json(self):
        ir, (u1, u2) = self._users()
        j1 = u1.split("# 入力IR\n", 1)[1].split("\n\n# 手順", 1)[0]
        self.assertEqual(json.loads(j1), ir)
        j2 = u2.split("# 入力IR\n", 1)[1].split("\n\n# 手順", 1)[0]
        self.assertEqual(json.loads(j2), with_sentences(v1_of(ir)))
        # 文の一覧は contradiction の直後に入る
        keys = list(json.loads(j2)["objective_card"])
        self.assertEqual(keys[keys.index("contradiction") + 1], "contradiction_sentences")
        self.assertEqual(json.loads(j2)["objective_card"]["contradiction_sentences"], [S1, S2])
        self.assertNotIn("## explanations", u1 + u2)  # 箇条書きの形式ではない

    def test_sections_of_second_call(self):
        _, (_, u2) = self._users()
        # 文の一覧はプロンプトの補助の節ではなく，入力IRの中にある
        self.assertNotIn("# contradiction の文", u2)
        self.assertIn("入力IRの objective_card.contradiction_sentences から，関係する文を1文ずつ", u2)
        self.assertIn("contradiction の quotes には，objective_card.contradiction_sentences の文を", u2)
        self.assertNotIn("# 目標の要素（objective から取り出したもの）", u2)
        self.assertIn("入力IRの objective_card.objective_elements は", u2)
        self.assertIn("# 出力の作り方", u2)
        self.assertNotIn("補助の一覧", u2)
        self.assertIn("- 部分問題には target_user・value・background を書かないでください", u2)

    def test_schema_outer_part_has_names_and_types_only(self):
        _, (u1, u2) = self._users()
        schema1 = u1.split("# 出力JSONスキーマ\n", 1)[1]
        self.assertIn('"（入力IRの最上位の項目）": "（入力IRと同じ値）"', schema1)
        self.assertIn('"（入力IRの objective_card の項目）": "（入力IRと同じ値）"', schema1)
        schema2 = u2.split("# 出力JSONスキーマ\n", 1)[1]
        self.assertIn('{\n  "（入力IRの最上位の項目）": "（入力IRと同じ値）",\n'
                      '  "problem_decomposition": {\n    "patterns": [', schema2)
        # patterns の中身は IRW の前と同じ（字下げだけが深くなる）
        flags_old = V2Flags(irw=False, c7=False)
        _, old = v2.build_decomposition_prompt(_card(fake_ir()), 3, flags_old, ELEMENTS)
        old_body = old.split("# 出力JSONスキーマ\n{\n", 1)[1].split("\n}\n", 1)[0]
        new_body = schema2.split('"problem_decomposition": {\n', 1)[1].split("\n  }\n}", 1)[0]
        self.assertEqual(new_body, "\n".join("  " + line for line in old_body.split("\n")))
        # IR の写しの部分に，特定の IR の項目名を書かない
        for name in ("session_id", "revision", "target_user_root_explanation"):
            self.assertNotIn(name, schema1 + schema2)

    def test_no_ir_1215_terms(self):
        ir = fake_ir()
        self.assertFalse([t for t in IR_1215_TERMS if t in json.dumps(ir, ensure_ascii=False)])
        _, users = self._users()
        _, client, _ = _decompose(_ok_responses(ir), ir=ir)
        texts = users + [c["messages"][0]["content"] for c in client.calls]
        joined = "\n".join(texts)
        for term in IR_1215_TERMS:
            self.assertNotIn(term, joined)


# --------------------------------------------------------------------------- #
# 4. 後処理
# --------------------------------------------------------------------------- #
class PostProcess(unittest.TestCase):

    def setUp(self):
        self.ir = fake_ir()
        self.result, _, self.check = _decompose(_ok_responses(self.ir), ir=self.ir)
        self.out = self.result.ir_record

    def test_existing_items_are_not_changed(self):
        for key in ("session_id", "revision", "stage", "log", "refs"):
            self.assertEqual(self.out[key], self.ir[key])
        card = dict(self.out["objective_card"])
        del card["objective_elements"]
        self.assertEqual(card.pop("contradiction_sentences"), [S1, S2])
        self.assertEqual(card, self.ir["objective_card"])

    def test_problem_decomposition_has_code_results(self):
        pd = self.out["problem_decomposition"]
        ids = [sp["subproblem_id"] for p in pd["patterns"] for sp in p["subproblems"]]
        self.assertEqual(ids, [f"SP-{i:03d}" for i in range(1, 7)])  # 振り直した後の ID
        sp = pd["patterns"][1]["subproblems"][0]
        self.assertEqual(sp["linked_ir_items"], ["problem", "contradiction", "objective"])
        self.assertEqual(sp["target_user"], self.ir["objective_card"]["target_user"])
        self.assertEqual(sp["contradiction"]["content"], S1)
        self.assertTrue(sp["quote_sources"])
        self.assertEqual(pd["validation"]["quotes"]["ng"], [])
        self.assertEqual(pd["ir_analysis"]["objective_elements_path"], "objective_card.objective_elements")
        self.assertNotIn("objective_elements", pd["ir_analysis"])
        # 検証は IR の文の一覧を参照し，一覧そのものは書かない
        cs = pd["validation"]["contradiction_sentences"]
        self.assertEqual(cs["sentences_path"], "objective_card.contradiction_sentences")
        self.assertNotIn("sentences", cs)
        self.assertEqual((cs["ok"], cs["total"]), (6, 6))
        self.assertEqual((pd["v2_flags"]["irw"], pd["v2_flags"]["c7"]), (True, False))

    def test_llm_output_itself_is_in_copy_check(self):
        raw = json.loads(self.check["calls"][1]["attempts"][0]["json_tries"][0]["raw"])
        self.assertEqual(raw["problem_decomposition"], decomposition_output())

    def test_divergence_log(self):
        log = self.out["divergence_log"]
        self.assertEqual([e["process"] for e in log],
                         [v2.PROCESS_GOALS, v2.PROCESS_SENTENCES, v2.PROCESS_DECOMPOSITION,
                          v2.PROCESS_POSTPROCESS])
        self.assertEqual([e["by"] for e in log], ["llm", "code", "llm", "code"])
        self.assertEqual(log[0]["added"], ["objective_card.objective_elements"])
        self.assertEqual(log[1]["added"], ["objective_card.contradiction_sentences"])
        self.assertNotIn("model", log[1])
        self.assertEqual(log[2]["added"], ["problem_decomposition"])
        for e in (log[0], log[2]):
            self.assertEqual(e["model"], {"requested": "fake-model", "response": "fake-model-2026"})
            self.assertEqual((e["attempts"], e["success_attempt"]), (1, 1))
            self.assertTrue(e["started_at"] and e["finished_at"])
        post = log[3]
        self.assertNotIn("model", post)
        self.assertIn("problem_decomposition.validation", post["added"])
        self.assertIn("problem_decomposition.patterns[*].subproblems[*].linked_ir_items", post["added"])
        self.assertIn("problem_decomposition.patterns[*].subproblems[*].contradiction.content", post["added"])
        # 追加と書き換えを分ける。scope_out の正規化（文字列 → オブジェクト）は追加ではなく書き換え
        self.assertFalse([a for a in post["added"] if "scope_out" in a])
        sp = "problem_decomposition.patterns[{}].subproblems[{}]"
        ids = [sp.format(p, s) + ".subproblem_id" for p in (1, 2) for s in (0, 1)]
        scope = [sp.format(p, s) + ".scope_out[0]" for p in (0, 1, 2) for s in (0, 1)]
        self.assertEqual(sorted(post["modified"]), sorted(ids + scope))
        self.assertEqual(post["removed"], [])
        # 書き換える前の値は ir_copy_check.json の生の出力にある
        raw = json.loads(self.check["calls"][1]["attempts"][0]["json_tries"][0]["raw"])
        self.assertEqual(raw["problem_decomposition"]["patterns"][1]["subproblems"][0]["subproblem_id"], "SP-001")
        self.assertEqual(self.out["problem_decomposition"]["patterns"][1]["subproblems"][0]["subproblem_id"],
                         "SP-003")


# --------------------------------------------------------------------------- #
# 5. 保存と読み込み（main.py を通す）
# --------------------------------------------------------------------------- #
class SaveAndLoad(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ir_path = os.path.join(self.tmp.name, "fake_ir.json")
        with open(self.ir_path, "w", encoding="utf-8") as f:
            json.dump(fake_ir(), f, ensure_ascii=False, indent=1)
        self.saved = (main_mod.build_client, main_mod.load_config)
        main_mod.load_config = lambda: _config()

    def tearDown(self):
        main_mod.build_client, main_mod.load_config = self.saved
        self.tmp.cleanup()

    def _hash(self):
        with open(self.ir_path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()

    def _main(self, responses, out):
        main_mod.build_client = lambda config: FakeClient(responses)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return main_mod.main(["--condition", "C", "--stop-after", "decomposition",
                                  "--decomposition-prompt", "v2", "--ir", self.ir_path, "--out-dir", out])

    def test_saved_files(self):
        before = self._hash()
        out = os.path.join(self.tmp.name, "out")
        self.assertEqual(self._main(_ok_responses(), out), 0)
        self.assertEqual(sorted(os.listdir(out)),
                         ["ir_copy_check.json", "ir_decomposed.json", "problem_decomposition.md"])
        self.assertEqual(self._hash(), before)  # 元の IR ファイルは変えない
        with open(os.path.join(out, "ir_decomposed.json"), encoding="utf-8") as f:
            ir_v2 = json.load(f)
        self.assertEqual(ir_v2["session_id"], "session-test-01")
        self.assertEqual(len(ir_v2["divergence_log"]), 4)

        # md は IR（v2）から作ったもので，分割結果から作ったものと同じ
        result, _, _ = _decompose(_ok_responses())
        md_path = os.path.join(self.tmp.name, "from_result.md")
        write_decomposition_markdown(result, md_path)
        with open(md_path, encoding="utf-8") as f, \
                open(os.path.join(out, "problem_decomposition.md"), encoding="utf-8") as g:
            self.assertEqual(f.read(), g.read())

        # IR（v2）を読み込める。後段へ渡すパターンは，分割結果から作ったものと同じ
        loaded = v2.load_any_decomposition_json(os.path.join(out, "ir_decomposed.json"))
        self.assertEqual(loaded.to_dict(), result.to_dict())
        self.assertEqual(v2.pattern_for_downstream(loaded, select_pattern(loaded)).to_dict(),
                         v2.pattern_for_downstream(result, select_pattern(result)).to_dict())

    def test_copy_check_is_saved_on_failure(self):
        bad = v1_of(fake_ir())
        bad["revision"] = 4
        out = os.path.join(self.tmp.name, "out")
        self.assertEqual(self._main([bad, bad, bad], out), 1)
        self.assertEqual(os.listdir(out), ["ir_copy_check.json"])
        with open(os.path.join(out, "ir_copy_check.json"), encoding="utf-8") as f:
            check = json.load(f)
        self.assertEqual(len(check["calls"][0]["attempts"]), 3)  # 既定の再試行 2 回

    def test_irw_disabled_writes_problem_decomposition_json(self):
        out = os.path.join(self.tmp.name, "out")
        main_mod.build_client = lambda config: FakeClient(
            [{"objective_elements": ELEMENTS}, decomposition_output()])
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = main_mod.main(["--condition", "C", "--stop-after", "decomposition",
                                  "--decomposition-prompt", "v2", "--v2-disable", "IRW",
                                  "--ir", self.ir_path, "--out-dir", out])
        self.assertEqual(code, 0)
        self.assertEqual(sorted(os.listdir(out)), ["problem_decomposition.json", "problem_decomposition.md"])


# --------------------------------------------------------------------------- #
# 6. IRW を無効にすれば，提出済みの第2版・C7 の実行と同じプロンプト
#    （あわせて，文の一覧を IR に入れる変更で呼び出し 1 が変わっていないこと）
# --------------------------------------------------------------------------- #
class GoalPromptUnchanged(unittest.TestCase):

    def test_first_call_is_same_as_first_irw_runs(self):
        """呼び出し 1 は，文の一覧を IR に入れる前の IRW の run1 で送ったものと一字一句同じ。"""
        path = os.path.join(ROOT, "experiments", "decomposer_irw", "runs", "run1", "calls.json")
        if not os.path.exists(path):
            self.skipTest(f"{path} がない")
        with open(path, encoding="utf-8") as f:
            sent = json.load(f)["calls"][0]
        record = load_and_select(os.path.join(ROOT, "data", "IR_1215.jsonl"))
        system, user = v2.build_goal_prompt(record.objective_card, V2Flags(), record.raw)
        self.assertEqual((system, user), (sent["system"], sent["user"]))

class ReproduceSubmitted(unittest.TestCase):

    def _check(self, run_dir, flags):
        path = os.path.join(ROOT, "experiments", "decomposer_v2", run_dir, "calls.json")
        if not os.path.exists(path):
            self.skipTest(f"{path} がない")
        with open(path, encoding="utf-8") as f:
            calls = json.load(f)["calls"]
        card = load_and_select(os.path.join(ROOT, "data", "IR_1215.jsonl")).objective_card
        elements = v2._parse_elements(json.loads(calls[0]["content"])["objective_elements"], True)
        built = [v2.build_goal_prompt(card, flags), v2.build_decomposition_prompt(card, 3, flags, elements)]
        sent = [(c["system_chars"], c["user_chars"]) for c in calls]
        self.assertEqual([(len(s), len(u)) for s, u in built], sent)
        return calls, built

    def test_submitted_v2(self):
        self._check(os.path.join("runs", "v2", "run1"), V2Flags.from_disabled(["IRW", "C7"]))

    def test_c7_run(self):
        calls, built = self._check(os.path.join("runs_c7", "v2c7", "run1"), V2Flags.from_disabled(["IRW"]))
        # この記録には送ったプロンプトの全文があるので，文字列そのものを比べる
        self.assertEqual([(c["system"], c["user"]) for c in calls], [tuple(b) for b in built])


# --------------------------------------------------------------------------- #
# 7. 設定
# --------------------------------------------------------------------------- #
class CopyRetrySetting(unittest.TestCase):

    def _load(self, env):
        keys = ("IR_COPY_MAX_RETRIES", "LLM_MAX_JSON_RETRIES")
        clean = {k: v for k, v in os.environ.items() if k not in keys}
        clean.update(env)
        # .env は読まない
        with mock.patch.object(config_mod, "load_dotenv", lambda *a, **k: False), \
                mock.patch.dict(os.environ, clean, clear=True):
            return config_mod.load_config()

    def test_default_and_invalid_values(self):
        self.assertEqual(self._load({}).ir_copy_max_retries, 2)
        self.assertEqual(self._load({"IR_COPY_MAX_RETRIES": ""}).ir_copy_max_retries, 2)
        self.assertEqual(self._load({"IR_COPY_MAX_RETRIES": "abc"}).ir_copy_max_retries, 2)

    def test_independent_of_json_retries(self):
        cfg = self._load({"IR_COPY_MAX_RETRIES": "5", "LLM_MAX_JSON_RETRIES": "0"})
        self.assertEqual((cfg.ir_copy_max_retries, cfg.max_json_retries), (5, 0))
        self.assertEqual(cfg.for_decomposition().ir_copy_max_retries, 5)


if __name__ == "__main__":
    unittest.main()
