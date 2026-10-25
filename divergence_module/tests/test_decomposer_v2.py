"""
test_decomposer_v2.py
=====================
問題分割プロンプト第2版（problem_decomposer_v2）の最小限のテスト。

divergence_module/ から実行する:
    .venv/bin/python -m unittest discover -s tests -v

LLM は呼ばず，決まった JSON を返す偽のクライアントで置き換える。
確かめること:
  1. すべてのフラグを無効にしたとき，第1版（subir）と同じ処理構成（呼び出し回数）・
     プロンプト文字列・出力スキーマ・検証結果になる
  2. 各フラグを有効にしたとき，処理・出力・検証が切り替わる
  3. 第2版のプロンプト（IR 以外の部分）に IR_1215 の語が入っていない
  4. 統合課題の除外（--include-integration）は第2版の出力だけに働き，第1版には影響しない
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

from config import AppConfig  # noqa: E402
from ir_loader import load_and_select  # noqa: E402
from models import ObjectiveCard  # noqa: E402
from output_writer import write_decomposition  # noqa: E402
from pattern_selector import select_pattern  # noqa: E402
import problem_decomposer as v1  # noqa: E402
import problem_decomposer_v2 as v2  # noqa: E402
from problem_decomposer_v2 import V2Flags  # noqa: E402

IR_PATH = os.path.join(ROOT, "data", "IR_1215.jsonl")


# --------------------------------------------------------------------------- #
# 偽のクライアント
# --------------------------------------------------------------------------- #
class _Msg:
    def __init__(self, content):
        self.content = content


class _Choice:
    def __init__(self, content):
        self.message = _Msg(content)


class _Resp:
    def __init__(self, content):
        self.choices = [_Choice(content)]
        self.model = "fake-model"


class FakeClient:
    """create() の呼び出しを記録し，用意した応答を順に返す。"""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.chat = self
        self.completions = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return _Resp(json.dumps(self.responses.pop(0), ensure_ascii=False))


def _config():
    return AppConfig(api_key="dummy", model="fake-model", temperature=0.7)


def _card():
    return load_and_select(IR_PATH).objective_card


def _neutral_card():
    """IR_1215 の語を含まない合成の IR（プロンプトの固定部分の確認用）。"""
    return ObjectiveCard(
        target_user="地方の図書館の司書",
        problem="蔵書の点検に手間がかかり，利用者の相談に応じる余裕がない。",
        contradiction="点検の正確さを保ちたい一方，人手が足りない。点検を省くと誤配架が増える。",
        objective="蔵書の所在が正しく記録され，相談の窓口が開いている体制。",
        value="利用者が本を探しやすくなる。",
        background="司書は2名で，開館中は窓口対応が続く。",
        problem_explanation=["点検は閉館後に行っている。"],
    )


# 第1版の形の応答（引用の不一致・scope_out の ID・パターンをまたいだ ID の重複を含む）
def _v1_response(card):
    return {
        "ir_analysis": {"objective_elements": [
            {"id": "G1", "element": "関わる時間の確保", "quote": "子どもと30〜60分は穏やかに関わる時間を確保"},
            {"id": "G2", "element": "食事づくり", "quote": "栄養と納得感のある食事づくり"},
            {"id": "G3", "element": "存在しない引用", "quote": "原文にない文字列"},
        ]},
        "patterns": [
            {"pattern_id": "DP-001", "pattern_name": "A", "viewpoint": "a", "reason": "r",
             "viewpoint_evidence": ["自炊負担が増え"],
             "subproblems": [
                 {"subproblem_id": "SP-001", "name": "n1", "description": "d1",
                  "problem": {"content": "c", "quotes": ["自炊負担が増え"]},
                  "objective": {"content": "c", "quotes": ["食事づくり"]},
                  "contradiction": {"content": "c", "quotes": ["手作り・栄養への納得感を守りたい"]},
                  "goal_elements": ["G1", "G2"], "scope_in": ["x"],
                  "scope_out": [{"content": "y", "subproblem_ids": ["SP-002"]}, "z"],
                  "ir_evidence": [{"ir_item": "problem", "quote": "心身の余裕が削られている"},
                                  {"ir_item": "unknown", "quote": "保育園"}],
                  "linked_ir_items": ["problem"], "search_intent": "s",
                  "constraints": ["c1"], "decomposition_axis": "ax"},
                 {"subproblem_id": "SP-002", "name": "n2", "description": "d2",
                  "problem": {"content": "c", "quotes": ["言い換えた引用"]},
                  "objective": {"content": "c", "quotes": []},
                  "contradiction": {"content": "", "quotes": []},
                  "goal_elements": ["G3", "G9"], "scope_in": [], "scope_out": [],
                  "ir_evidence": [], "linked_ir_items": [], "search_intent": "s",
                  "constraints": [], "decomposition_axis": "ax"},
             ]},
            {"pattern_id": "DP-002", "pattern_name": "B", "viewpoint": "b", "reason": "r",
             "subproblems": [
                 {"subproblem_id": "SP-001", "name": "n3", "description": "d3",
                  "goal_elements": ["G1"]},
             ]},
        ],
    }


def _strip_meta(d):
    d = copy.deepcopy(d)
    d.pop("prompt_version", None)
    d.pop("v2_flags", None)
    return d


def _shape(obj):
    """値を除いた構造（キーと型）。出力スキーマの比較用。"""
    if isinstance(obj, dict):
        return {k: _shape(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_shape(v) for v in obj]
    return type(obj).__name__


# --------------------------------------------------------------------------- #
# 1. すべて無効 ＝ 第1版
# --------------------------------------------------------------------------- #
class AllOffEqualsV1(unittest.TestCase):

    def test_prompt_string_is_identical(self):
        for card in (_card(), _neutral_card()):
            for n in (3, 2):
                self.assertEqual(v1._build_prompt_subir(card, n),
                                 v2.build_decomposition_prompt(card, n, V2Flags.all_off()))

    def test_processing_output_and_validation_are_identical(self):
        card = _card()
        resp = _v1_response(card)
        c1, c2 = FakeClient([resp]), FakeClient([resp])
        r1 = v1.decompose_problem(card, c1, _config(), num_patterns=3, prompt_version="subir")
        r2 = v2.decompose_problem_v2(card, c2, _config(), num_patterns=3, flags=V2Flags.all_off())
        # 処理構成: 呼び出しは 1 回で，送った内容（プロンプト・モデル・温度）も同じ
        self.assertEqual(len(c1.calls), 1)
        self.assertEqual(c1.calls, c2.calls)
        d1, d2 = r1.to_dict(), r2.to_dict()
        self.assertEqual(d2["prompt_version"], "v2")
        self.assertEqual(d2["v2_flags"], V2Flags.all_off().to_dict())
        # 出力（スキーマ・値）と検証結果が同じ。違うのは prompt_version の値と v2_flags だけ
        self.assertEqual(_strip_meta(d1), _strip_meta(d2))
        self.assertEqual(list(_strip_meta(d1).keys()), list(_strip_meta(d2).keys()))
        self.assertEqual(_shape(_strip_meta(d1)), _shape(_strip_meta(d2)))
        # 検証で不一致が検出されていること（同じ規則が働いていることの確認）
        self.assertGreater(len(d1["validation"]["quotes"]["ng"]), 0)
        self.assertEqual(d1["validation"]["ids"]["duplicate_ids_in_llm_output"], ["SP-001"])

    def test_markdown_is_identical(self):
        card = _card()
        resp = _v1_response(card)
        r1 = v1.decompose_problem(card, FakeClient([resp]), _config(), 3, "subir")
        r2 = v2.decompose_problem_v2(card, FakeClient([resp]), _config(), 3, V2Flags.all_off())
        with tempfile.TemporaryDirectory() as tmp:
            out = []
            for name, r in (("a", r1), ("b", r2)):
                write_decomposition(r, os.path.join(tmp, name + ".json"), os.path.join(tmp, name + ".md"))
                with open(os.path.join(tmp, name + ".md"), encoding="utf-8") as f:
                    out.append(f.read().replace("プロンプトの版: subir", "").replace("プロンプトの版: v2", ""))
            self.assertEqual(out[0], out[1])


# --------------------------------------------------------------------------- #
# 2. フラグごとの切り替え
# --------------------------------------------------------------------------- #
S1 = "手作り・栄養への納得感を守りたい一方、仕事後の限られた時間で送迎・調理・片付けをこなさねばならない。"
S2 = "家事を減らすと納得度が下がり、子どもとの情緒的な関わりも増えにくい。"


def _only(name):
    flags = V2Flags.all_off()
    setattr(flags, name, True)
    return flags


def _sp(sid, **kw):
    base = {"subproblem_id": sid, "name": "n" + sid, "description": "d",
            "problem": {"content": "c", "quotes": ["自炊負担が増え"]},
            "objective": {"content": "c", "quotes": ["食事づくり"]},
            "contradiction": {"content": "", "quotes": []},
            "goal_elements": ["G1"], "scope_in": [], "scope_out": [],
            "ir_evidence": [], "search_intent": "s", "constraints": [], "decomposition_axis": "ax"}
    base.update(kw)
    return base


def _resp(patterns, elements=None):
    d = {"patterns": patterns}
    if elements is not None:
        d["ir_analysis"] = {"objective_elements": elements}
    return d


EL_V1 = [{"id": "G1", "element": "e", "quote": "食事づくり"}]
EL_V2 = [{"id": "G1", "content": "食事をつくる", "conditions": ["栄養と納得感のある"],
          "quotes": ["栄養と納得感のある食事づくり"]},
         {"id": "G2", "content": "片付ける", "conditions": ["必要最小限の", "無理なく"],
          "quotes": ["必要最小限の片付け", "無理なく"]}]


class FlagSwitches(unittest.TestCase):

    def test_c1a_two_calls_and_goal_elements_from_first_call(self):
        card = _card()
        client = FakeClient([{"objective_elements": EL_V1},
                             _resp([{"subproblems": [_sp("SP-001"), _sp("SP-002")]}])])
        r = v2.decompose_problem_v2(card, client, _config(), 1, _only("c1a"))
        self.assertEqual(len(client.calls), 2)
        first_user = client.calls[0]["messages"][1]["content"]
        second_user = client.calls[1]["messages"][1]["content"]
        self.assertIn("目標の要素の取り出しだけ", first_user)
        self.assertIn("# 目標の要素（objective から取り出したもの）\n- G1: e", second_user)
        self.assertNotIn('"ir_analysis"', second_user)
        self.assertEqual(r.ir_analysis["objective_elements"], EL_V1)
        self.assertEqual(r.validation["quotes"]["ng"], [])

    def test_c1b_elements_with_conditions_in_single_call(self):
        card = _card()
        client = FakeClient([_resp([{"subproblems": [_sp("SP-001", goal_elements=["G1", "G2"])]}],
                                   elements=EL_V2)])
        r = v2.decompose_problem_v2(card, client, _config(), 1, _only("c1b"))
        self.assertEqual(len(client.calls), 1)
        user = client.calls[0]["messages"][1]["content"]
        self.assertIn("# 目標の要素の定義", user)
        self.assertIn('"conditions": ["達成条件"]', user)
        self.assertEqual(r.ir_analysis["objective_elements"][1]["conditions"], ["必要最小限の", "無理なく"])
        wheres = [c["where"] for c in r.validation["quotes"]["ng"]]
        self.assertFalse(any(w.startswith("ir_analysis") for w in wheres))
        self.assertEqual(r.validation["goal_coverage"]["DP-001"]["unassigned"], [])

    def test_c1a_with_c1b_uses_definition_in_first_call_only(self):
        flags = _only("c1a")
        flags.c1b = True
        card = _card()
        sys1, user1 = v2.build_goal_prompt(card, flags)
        _, user2 = v2.build_decomposition_prompt(card, 3, flags, EL_V2)
        self.assertIn("# 目標の要素の定義", user1)
        self.assertNotIn("# 目標の要素の定義", user2)
        self.assertIn("達成条件: 必要最小限の / 無理なく", user2)

    def test_c2_overlaps_checked_within_pattern_and_renumbered(self):
        card = _card()
        pats = [
            {"subproblems": [_sp("X1", overlaps=[{"subproblem_id": "X2", "content": "共通"}],
                                 scope_out=["扱わない"]),
                             _sp("X2", overlaps=[{"subproblem_id": "Y1", "content": "他パターン"}])]},
            {"subproblems": [_sp("Y1"), _sp("Y2", overlaps=[{"subproblem_id": "Y2", "content": "自分"}])]},
        ]
        r = v2.decompose_problem_v2(card, FakeClient([_resp(pats, EL_V1)]), _config(), 2, _only("c2"))
        sp1 = r.patterns[0].subproblems[0]
        self.assertEqual(sp1.overlaps[0].subproblem_id, "SP-002")  # X2 → SP-002 に付け替え
        self.assertEqual(sp1.scope_out[0].subproblem_ids, [])
        ov = r.validation["overlaps"]
        self.assertEqual((ov["total"], ov["ok"]), (3, 1))
        d = r.to_dict()
        self.assertIn("overlaps", d["patterns"][0]["subproblems"][0])
        self.assertNotIn("subproblem_type", d["patterns"][0]["subproblems"][0])
        self.assertIn('"overlaps"', v2.build_decomposition_prompt(card, 2, _only("c2"))[1])

    def test_c3_pattern_fields(self):
        card = _card()
        pats = [{"division_basis": "原因の違い", "difference_from_others": "DP-002 は場面",
                 "subproblems": [_sp("SP-001"), _sp("SP-002")]}]
        r = v2.decompose_problem_v2(card, FakeClient([_resp(pats, EL_V1)]), _config(), 1, _only("c3"))
        d = r.to_dict()["patterns"][0]
        self.assertEqual(d["division_basis"], "原因の違い")
        self.assertEqual(d["difference_from_others"], "DP-002 は場面")
        self.assertIn("# 分割パターンどうしの違い", v2.build_decomposition_prompt(card, 1, _only("c3"))[1])

    def test_c4_integration_excluded_from_coverage_and_counts(self):
        card = _card()
        els = [{"id": "G1", "element": "e", "quote": "食事づくり"},
               {"id": "G2", "element": "f", "quote": "片付け"}]
        pats = [{"subproblems": [
            _sp("A", subproblem_type="regular", goal_elements=["G1"]),
            _sp("B", subproblem_type="regular", goal_elements=["G1"]),
            _sp("C", subproblem_type="integration", goal_elements=["G2"],
                related_subproblem_ids=["A", "B"],
                contradiction={"content": "c", "quotes": [S1]}),
            _sp("D", subproblem_type="integration", related_subproblem_ids=["A", "Z"]),
        ]}]
        r = v2.decompose_problem_v2(card, FakeClient([_resp(pats, els)]), _config(), 1, _only("c4"))
        v = r.validation
        # G2 は統合課題にしか割り当てられていないので未割り当て
        self.assertEqual(v["goal_coverage"]["DP-001"]["unassigned"], ["G2"])
        self.assertEqual(v["subproblem_count"]["per_pattern"]["DP-001"], 2)
        info = v["integration"]["per_pattern"]["DP-001"]
        self.assertEqual(info["count"], 2)
        self.assertFalse(info["ok_count"])
        kinds = {(p["subproblem_id"], p["kind"]) for p in info["problems"]}
        self.assertIn(("SP-004", "unknown_related_ids"), kinds)
        self.assertIn(("SP-004", "no_contradiction_quote"), kinds)
        self.assertNotIn(("SP-003", "no_contradiction_quote"), kinds)
        self.assertEqual(r.patterns[0].subproblems[2].related_subproblem_ids, ["SP-001", "SP-002"])

    def test_c5_contradiction_sentence_match(self):
        card = _card()
        self.assertEqual(v2.split_sentences(card.contradiction), [S1, S2])
        pats = [{"subproblems": [
            _sp("A", contradiction={"quotes": [S1, S2.rstrip("。")]}, contradiction_note="解釈"),
            _sp("B", contradiction={"content": "LLMが書いた内容", "quotes": ["家事を減らすと納得度が下がり"]}),
        ]}]
        r = v2.decompose_problem_v2(card, FakeClient([_resp(pats, EL_V1)]), _config(), 1, _only("c5"))
        cs = r.validation["contradiction_sentences"]
        self.assertEqual((cs["total"], cs["ok"]), (3, 2))  # 文の途中の切り取りは不一致
        a, b = r.patterns[0].subproblems
        self.assertEqual(a.contradiction.content, S1 + S2.rstrip("。"))  # 内容はコードが作る
        self.assertEqual(b.contradiction.content, "家事を減らすと納得度が下がり")
        self.assertEqual(a.contradiction_note, "解釈")
        self.assertNotIn("解釈", json.dumps(a.as_ir_dict(), ensure_ascii=False))  # 後段に渡さない
        user = v2.build_decomposition_prompt(card, 1, _only("c5"))[1]
        self.assertIn("# contradiction の文\n- 文1: " + S1 + "\n- 文2: " + S2, user)

    def test_c6_linked_ir_items_derived_from_quote_pairs(self):
        card = _card()
        pats = [{"viewpoint_evidence": [{"ir_item": "problem", "quote": "自炊負担が増え"},
                                        {"ir_item": "value", "quote": "自炊負担が増え"}],
                 "subproblems": [
                     _sp("A", linked_ir_items=["target_user", "value"],  # LLM の値は使わない
                         ir_evidence=[
                             {"ir_item": "background", "quote": "持ち帰り業務もあり"},       # 本文
                             {"ir_item": "problem", "quote": "食卓の15〜30分程度にとどまる"},  # 根拠の記述
                             {"ir_item": "value", "quote": "心身の余裕が削られている"},      # 項目違い
                         ]),
                     _sp("B", problem={"content": "c", "quotes": []},
                         objective={"content": "c", "quotes": []}),
                 ]}]
        r = v2.decompose_problem_v2(card, FakeClient([_resp(pats, EL_V1)]), _config(), 1, _only("c6"))
        a, b = r.patterns[0].subproblems
        self.assertEqual(a.linked_ir_items, ["problem", "objective", "background"])
        self.assertEqual(b.linked_ir_items, [])
        by_quote = {s.quote: s for s in a.quote_sources}
        self.assertEqual(by_quote["食卓の15〜30分程度にとどまる"].location, "explanation")
        self.assertEqual(by_quote["持ち帰り業務もあり"].location, "text")
        ng = by_quote["心身の余裕が削られている"]
        self.assertEqual((ng.status, ng.found_in), ("ng", ["problem"]))
        # viewpoint_evidence は指定の項目で照合する（value には無いので不一致）
        ng_where = [c["where"] for c in r.validation["quotes"]["ng"]]
        self.assertIn("DP-001/viewpoint_evidence[1](value)", ng_where)
        self.assertNotIn("DP-001/viewpoint_evidence[0](problem)", ng_where)
        d = r.to_dict()["patterns"][0]
        self.assertEqual(d["viewpoint_evidence"][0], {"ir_item": "problem", "quote": "自炊負担が増え"})
        self.assertNotIn("viewpoint_evidence_items", d)
        user = v2.build_decomposition_prompt(card, 1, _only("c6"))[1]
        self.assertNotIn('"linked_ir_items"', user)

    def test_locate_quote_in_multiple_items(self):
        card = _card()
        src = v2.locate_quote(card, "problem", "子ども")
        self.assertEqual(src.status, "ok")
        self.assertIn("target_user", src.also_in)

    def test_all_on_roundtrip_save_and_load(self):
        card = _card()
        pats = [{"division_basis": "b", "difference_from_others": "d",
                 "viewpoint_evidence": [{"ir_item": "problem", "quote": "自炊負担が増え"}],
                 "subproblems": [
                     _sp("A", subproblem_type="regular", overlaps=[{"subproblem_id": "B", "content": "c"}],
                         scope_out=["x"], contradiction={"quotes": [S1]},
                         ir_evidence=[{"ir_item": "problem", "quote": "自炊負担が増え"}]),
                     _sp("B", subproblem_type="regular"),
                     _sp("C", subproblem_type="integration", related_subproblem_ids=["A", "B"],
                         contradiction={"quotes": [S2]}),
                 ]}]
        client = FakeClient([{"objective_elements": EL_V2}, _resp(pats)])
        # IRW より前の全フラグ有効（IRW は tests/test_ir_passthrough.py で確かめる）
        r = v2.decompose_problem_v2(card, client, _config(), 1, V2Flags(irw=False))
        self.assertEqual(len(client.calls), 2)
        with tempfile.TemporaryDirectory() as tmp:
            jp = os.path.join(tmp, "d.json")
            write_decomposition(r, jp, os.path.join(tmp, "d.md"))
            loaded = v2.load_any_decomposition_json(jp)
        self.assertEqual(loaded.to_dict(), r.to_dict())
        self.assertTrue(loaded.patterns[0].subproblems[2].is_integration)


# --------------------------------------------------------------------------- #
# 3. 第2版のプロンプトに IR_1215 の語が入っていない
# --------------------------------------------------------------------------- #
IR_1215_TERMS = ["家事", "育児", "食事", "子ども", "夕食", "夕方", "調理", "片付け", "送迎", "保育園",
                 "自炊", "外食", "総菜", "栄養", "納得感", "17〜20時", "30〜60分", "平日", "母親",
                 "終えられる状態", "無理なく", "穏やか"]


EL_NEUTRAL = [{"id": "G1", "content": "蔵書の所在を記録する", "conditions": ["正しく"],
               "quotes": ["蔵書の所在が正しく記録され"]}]


class NoIRTermsInPrompt(unittest.TestCase):

    def test_v2_prompts_do_not_contain_ir_1215_terms(self):
        card = _neutral_card()
        # IRW のプロンプトは tests/test_ir_passthrough.py で確かめる（IR のレコード全体が要るため）
        variants = [V2Flags(irw=False)] + [_only(n.lower()) for n in v2.FLAG_NAMES if n != "IRW"]
        for flags in variants:
            texts = list(v2.build_goal_prompt(card, flags))
            texts += list(v2.build_decomposition_prompt(card, 3, flags,
                                                        EL_NEUTRAL if flags.c1a else None))
            joined = "\n".join(texts)
            for term in IR_1215_TERMS:
                self.assertNotIn(term, joined, f"{term} がプロンプトに入っている（flags={flags}）")

    def test_neutral_card_is_neutral(self):
        text = json.dumps(_neutral_card().__dict__, ensure_ascii=False)
        for term in IR_1215_TERMS:
            self.assertNotIn(term, text)


# --------------------------------------------------------------------------- #
# 4. 統合課題の除外は第2版だけ
# --------------------------------------------------------------------------- #
class IntegrationOnlyForV2(unittest.TestCase):

    def _v2_result(self):
        pats = [{"subproblems": [_sp("A", subproblem_type="regular"), _sp("B", subproblem_type="regular"),
                                 _sp("C", subproblem_type="integration", related_subproblem_ids=["A", "B"],
                                     contradiction={"quotes": [S1]})]}]
        return v2.decompose_problem_v2(_card(), FakeClient([_resp(pats, EL_V1)]), _config(), 1,
                                       _only("c4"))

    def test_v2_excludes_integration_by_default(self):
        r = self._v2_result()
        pattern = select_pattern(r)
        self.assertEqual(len(pattern.subproblems), 3)  # select_pattern 自体は変えていない
        down = v2.pattern_for_downstream(r, pattern, include_integration=False)
        self.assertEqual([sp.subproblem_id for sp in down.subproblems], ["SP-001", "SP-002"])
        self.assertEqual(len(pattern.subproblems), 3)  # 元の分割結果は変えない
        self.assertIs(v2.pattern_for_downstream(r, pattern, include_integration=True), pattern)

    def test_v1_is_not_affected(self):
        card = _card()
        r1 = v1.decompose_problem(card, FakeClient([_v1_response(card)]), _config(), 3, "subir")
        before = r1.to_dict()
        pattern = select_pattern(r1)
        for include in (False, True):
            self.assertIs(v2.pattern_for_downstream(r1, pattern, include), pattern)
        self.assertEqual(r1.to_dict(), before)

    def test_v1_saved_file_loads_with_v1_loader(self):
        paths = [os.path.join(ROOT, "data", "decompositions", "IR_1215_decomposition_1005.json"),
                 os.path.join(ROOT, "experiments", "decomposer_subir", "runs", "subir_55", "run1",
                              "problem_decomposition.json")]
        for path in paths:
            if not os.path.exists(path):
                continue
            a = v1.load_decomposition_json(path)
            b = v2.load_any_decomposition_json(path)
            self.assertEqual(type(a), type(b))
            self.assertEqual(a.to_dict(), b.to_dict())

    def test_cli_flags(self):
        import main
        args = main.parse_args(["--decomposition-prompt", "v2", "--v2-disable", "C1a,c5"])
        flags = V2Flags.from_disabled(args.v2_disable.split(","))
        self.assertFalse(flags.c1a)
        self.assertFalse(flags.c5)
        self.assertTrue(flags.c6)
        with self.assertRaises(SystemExit):
            main.parse_args(["--decomposition-prompt", "subir", "--v2-disable", "C1a"])
        with self.assertRaises(v1.ProblemDecompositionError):
            V2Flags.from_disabled(["C9"])


if __name__ == "__main__":
    unittest.main()
