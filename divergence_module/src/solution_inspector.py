"""
solution_inspector.py
=====================
解決策の点検（確信度）。2026-12-06 から試行中の流れ（直接解く → 検索 → 分割）で，
解決策が IR の項目を満たすかを確かめる（docs/research_context.md の「試行中の方針」，
docs/23238486_打ち合わせ資料_1130.docx の 4 章と別紙）。

    1. 点検の項目は，LLM ではなくプログラムが IR から作る（inspection_items）。
       目標の要素（objective_card.objective_elements。S0 で追加したもの）と，
       contradiction を句点で区切った文（objective_card.contradiction_sentences）。
    2. 1 回の呼び出しで，解決策の候補 1 つと項目 1 つを判定する。LLM には 2 つの問い
       （手立てが書かれているか／一般的な知識だけで満たされると言えるか）に答えさせ，
       印（○・△・×）はプログラムが決める（mark_from_answers）。
    3. 手立てにあたる部分の引用（evidence）が案の文に含まれるかを，空白・改行を除いて確かめる。
       含まれないのに「書かれている」と答えたときは × にする（甘い判定を防ぐ。2026-12-06 の仮の決め）。
    4. 同じ組を 3 回判定し，○ は 3 回とも ○ のとき，× は 2 回以上 × のとき，それ以外は △ にまとめる。
    5. × が最も少なく，同じなら △ が最も少ない候補を最もよい候補とし，次の段階を決める。

判定の基準には版がある（CRITERIA）。v1 は別紙の案のまま，v2（既定）は案 A
（問い 2 を「手立てが一般的な知識で妥当と言えるか」にしたもの。2026-12-06）。

判定の入力は，項目（種類・内容・達成条件・原文の引用）と解決策の文だけとする。
解決策が自分で書いた「どの項目に応えるか」は見せない（solution_text は項目の ID を含めない）。
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from config import AppConfig
from ir_passthrough import chat_json_recorded, now

MARK_OK = "○"
MARK_UNSURE = "△"
MARK_NG = "×"

ROUTE_DONE = "done"      # すべて ○ → 完了
ROUTE_SEARCH = "search"  # △ だけ → 検索（S2）
ROUTE_SPLIT = "split"    # × がある → 分割できるかの判定（S3）

Q1_VALUES = ("written", "not_written", "conflicts")
Q2_VALUES = ("yes", "no")

KIND_GOAL = "goal"
KIND_CONTRADICTION = "contradiction"
KIND_LABELS = {KIND_GOAL: "目標の要素", KIND_CONTRADICTION: "両立しにくい事柄"}


class InspectionError(Exception):
    """点検を実行できないとき（項目が作れない，JSON の再試行切れなど。処理の失敗として止める）。"""


# --------------------------------------------------------------------------- #
# 点検の項目
# --------------------------------------------------------------------------- #
def _as_list(value: Any) -> List[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def inspection_items(ir: Dict[str, Any]) -> List[Dict[str, Any]]:
    """IR から点検の項目を作る。目標の要素（G1, G2, …）のあとに contradiction の文（C1, C2, …）。

    目標の要素の ID は S0 の出力のものを使い，contradiction の文は配列の順に C1, C2, … とする。
    """
    card = ir.get("objective_card") if isinstance(ir, dict) else None
    if not isinstance(card, dict):
        raise InspectionError("IR に objective_card がありません。")
    items: List[Dict[str, Any]] = []
    for i, el in enumerate(card.get("objective_elements") or [], start=1):
        if not isinstance(el, dict):
            continue
        items.append({
            "id": str(el.get("id") or f"G{i}").strip(),
            "kind": KIND_GOAL,
            "content": str(el.get("content") or "").strip(),
            "conditions": _as_list(el.get("conditions")),
            "quotes": _as_list(el.get("quotes")),
        })
    for i, sentence in enumerate(card.get("contradiction_sentences") or [], start=1):
        items.append({
            "id": f"C{i}",
            "kind": KIND_CONTRADICTION,
            "content": str(sentence).strip(),
            "conditions": [],
            "quotes": [str(sentence).strip()],
        })
    if not any(it["kind"] == KIND_GOAL for it in items):
        raise InspectionError("IR に目標の要素（objective_card.objective_elements）がありません。"
                              "S0（目標の要素の取り出し）の後の IR を渡してください。")
    return items


# --------------------------------------------------------------------------- #
# プロンプト（別紙の案のとおり）
# --------------------------------------------------------------------------- #
SYSTEM_INSPECT = (
    "あなたは，ソフトウェア企画支援の研究で，利用者の問題に対する解決策の案を判定する評価者です。\n"
    "与えられた判定の基準だけに従って判定してください。基準にない観点（文章のうまさ，\n"
    "案の良し悪し，新しさなど）は考えないでください。出力は指定されたJSON形式のみとし，\n"
    "説明文やMarkdownは出力しないでください。"
)

# 別紙（打ち合わせ資料_1130）の案のままの基準。実験 1 の 1 回目に使った（2026-12-06）
CRITERIA_V1 = """# 判定の基準
次の2つの問いに順に答えてください。

問い1：解決策の案に，この項目に向けた手立てが書かれているか。
- written（書かれている）: 項目の内容に対して，何をするかが案の文から読み取れる。
  目標の要素なら，その行為や成果に向けた手立て。両立しにくい事柄なら，
  両側のどちらも損なわない手立て。
- not_written（書かれていない）: 項目に触れていない。両立しにくい事柄の片側だけに
  触れている。「効率化する」「管理する」のように，何をするかが分からない言葉だけで
  書かれている。
- conflicts（反する）: 案の手立てが，項目の内容か達成条件と食い違う。

問い2（問い1が written のときだけ答える）：その手立てで項目が満たされると，
一般的な知識だけで言えるか。
- yes（言える）: 日常的に広く知られている方法や，既存のソフトウェアの一般的な
  機能として知られた効果によって，内容と達成条件がすべて満たされると言える。
- no（言えない）: 満たされるかどうかが，研究の知見，専門的な技術，具体的な事例，
  人の行動や心理についての知見など，一般的な知識では確かでないものに左右される。
  または，達成条件のどれかを満たすかが案から分からない。

案の文に書かれていないことは，補って考えないでください。
どちらとも言えないときは，問い1では not_written，問い2では no を選んでください。
案の良し悪し，新しさ，実現のしやすさは判定しないでください。
"""

# 案 A（2026-12-06）。実験 1 の 1 回目で，気持ちや感じ方にかかわる達成条件（穏やかに・納得感・
# 無理なく）が「満たされると言える」ことはなく，○ が 1 回も出なかったため，問い 2 を「満たされる保証」
# から「手立てが一般的な知識で妥当と言えるか」に変えた。問い 1 では，ほかの項目への手立ての結果として
# この項目が満たされると補って読まないことを明記した（子どもに触れていない案が △ になった例があったため）。
CRITERIA_V2 = """# 判定の基準
次の2つの問いに順に答えてください。

問い1：解決策の案に，この項目に向けた手立てが書かれているか。
- written（書かれている）: 項目の内容に対して，何をするかが案の文から読み取れる。
  目標の要素なら，その行為や成果に向けた手立て。両立しにくい事柄なら，
  両側のどちらも損なわない手立て。
- not_written（書かれていない）: 項目に触れていない。両立しにくい事柄の片側だけに
  触れている。「効率化する」「管理する」のように，何をするかが分からない言葉だけで
  書かれている。
- conflicts（反する）: 案の手立てが，項目の内容か達成条件と食い違う。
手立ては，この項目に向けたものとして案の文に書かれている必要があります。
ほかのことへの手立ての結果としてこの項目が満たされるだろう（例: 家事が減れば
子どもと関わる時間ができるだろう）と推測して，written としないでください。

問い2（問い1が written のときだけ答える）：その手立ては，項目の内容と達成条件を
満たすための方法として，一般的な知識で妥当と言えるか。
- yes（言える）: 日常的に広く知られている方法や，既存のソフトウェアの一般的な
  機能を使った手立てであり，内容と達成条件のそれぞれに向けた手立てが案に書かれていて，
  それらが一般的な知識で妥当と言える。
  「穏やかに」「納得感」「無理なく」のような，気持ちや感じ方にかかわる達成条件は，
  それに向けた手立てが書かれていて，その手立てが一般的な知識で妥当と言えれば yes とする。
  利用者が実際にそう感じるかの保証は求めない。
- no（言えない）: 手立てが妥当かどうかの判断に，研究の知見，専門的な技術，
  具体的な事例，人の行動や心理についての専門的な知見など，一般的な知識では
  確かでないものが必要。または，達成条件のどれかに向けた手立てが案に書かれていない。

案の文に書かれていないことは，補って考えないでください。
どちらとも言えないときは，問い1では not_written，問い2では no を選んでください。
案の良し悪し，新しさ，実現のしやすさは判定しないでください。
"""

CRITERIA = {"v1": CRITERIA_V1, "v2": CRITERIA_V2}
CRITERIA_VERSION = "v2"  # 既定の判定の基準

SCHEMA = """# 出力JSONスキーマ
{"q1": "written / not_written / conflicts",
 "q2": "yes / no / null（q1 が written でないとき）",
 "evidence": "手立てにあたる部分を案からそのまま引用した文字列（ないときは空文字）",
 "reason": "判定の理由（1文）"}
"""


def build_inspection_prompt(item: Dict[str, Any], solution_text: str,
                            criteria_version: str = CRITERIA_VERSION) -> Dict[str, str]:
    """1 つの項目と 1 つの解決策の案を判定する system / user プロンプト。

    criteria_version は判定の基準の版（v1＝別紙の案のまま，v2＝案 A）。
    """
    lines = [
        "# 判定の対象",
        "ある利用者の問題に対して出された解決策の案と，その問題の項目の1つです。",
        "",
        "## 項目",
        f"- 種類: {KIND_LABELS.get(item['kind'], item['kind'])}",
        f"- 内容: {item['content']}",
    ]
    if item["kind"] == KIND_GOAL:
        lines.append(f"- 達成条件: {' / '.join(item['conditions']) if item['conditions'] else '（なし）'}")
    lines.append(f"- 原文からの引用: {' / '.join(item['quotes']) if item['quotes'] else '（なし）'}")
    lines += ["", "## 解決策の案", solution_text.strip(), "", CRITERIA[criteria_version], SCHEMA,
              "# 出力\n上記スキーマに従うJSONオブジェクトのみを出力してください。"]
    return {"system": SYSTEM_INSPECT, "user": "\n".join(lines)}


# --------------------------------------------------------------------------- #
# 印の決め方
# --------------------------------------------------------------------------- #
def _squash(text: str) -> str:
    return re.sub(r"\s+", "", str(text or ""))


# 引用の全体を囲んだかぎ括弧（LLM が付けることがある）
_OUTER_QUOTES = (("「", "」"), ("『", "』"), ('"', '"'), ("“", "”"))


def _quote_key(text: str) -> str:
    """引用の照合用の値。空白・改行を除き，二重かぎ括弧を一重にそろえる。"""
    return _squash(text).replace("『", "「").replace("』", "」")


# 複数の部分をつないだ引用の区切り（実験 2 で「」「」・／・；でつないだり，別の箇条書きの文を
# 続けて書いたりして返した例があったため。2026-12-06）。句点のあとと箇条書きの記号「・」でも区切り，
# 文ごとに案にあるかを確かめる（語を省いたり書き換えたりした引用は，含まれないとする）
_EVIDENCE_SEPARATORS = re.compile(r"」\s*「|』\s*『|[／/；;\n・]|(?<=。)|…|\.\.\.")


def _strip_outer(text: str) -> str:
    """引用の全体を囲んだかぎ括弧を外す（対になっているときだけ。何重でも）。"""
    changed = True
    while changed and len(text) > 2:
        changed = False
        for left, right in _OUTER_QUOTES:
            if text.startswith(left) and text.endswith(right):
                text = text[1:-1]
                changed = True
    return text


def evidence_fragments(evidence: str) -> List[str]:
    """引用を，つながれた部分ごとに分ける。各部分の外側のかぎ括弧と，端の開き・閉じの片方だけの括弧を除く。"""
    parts = []
    for raw in _EVIDENCE_SEPARATORS.split(str(evidence or "")):
        part = _strip_outer(_quote_key(raw))
        part = part.lstrip("「『").rstrip("」』") if part.count("「") != part.count("」") else part
        if part:
            parts.append(part)
    return parts


def evidence_in_solution(evidence: str, solution_text: str) -> bool:
    """引用が案の文に含まれるか。空の引用は含まれないとする。

    空白・改行を除き，二重かぎ括弧を一重にそろえて比べる。そのままでは含まれないときは，
    引用の全体を囲んだかぎ括弧を外して比べ直す（実験 1 の G2-un2）。それでも含まれないときは，
    案の離れた部分をつないだ引用とみなして部分に分け，すべての部分が案に含まれれば含まれるとする
    （実験 2。2026-12-06）。
    """
    ev = _quote_key(evidence)
    target = _quote_key(solution_text)
    if not ev:
        return False
    if ev in target or _strip_outer(ev) in target:
        return True
    parts = evidence_fragments(evidence)
    return bool(parts) and all(p in target for p in parts)


def _norm(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip().lower()
    return text or None


def mark_from_answers(answer: Dict[str, Any], solution_text: str) -> Dict[str, Any]:
    """LLM の答え（q1・q2・evidence）から印を決める。

    written かつ yes → ○，written かつ no → △，それ以外 → ×。
    決められた値以外の答えは，迷ったときと同じく悪い方（q1 は not_written，q2 は no）とみなす。
    written なのに引用が案の文にないときは × にする（mark_before_evidence_check に元の印を残す）。
    """
    q1 = _norm(answer.get("q1"))
    q2 = _norm(answer.get("q2"))
    valid = q1 in Q1_VALUES and (q1 != "written" or q2 in Q2_VALUES)
    q1_used = q1 if q1 in Q1_VALUES else "not_written"
    q2_used = q2 if q2 in Q2_VALUES else "no"
    if q1_used == "written":
        mark = MARK_OK if q2_used == "yes" else MARK_UNSURE
    else:
        mark = MARK_NG
    evidence = str(answer.get("evidence") or "")
    found = evidence_in_solution(evidence, solution_text)
    final = mark
    if q1_used == "written" and not found:
        final = MARK_NG
    return {"q1": answer.get("q1"), "q2": answer.get("q2"), "evidence": evidence,
            "reason": str(answer.get("reason") or ""), "answer_valid": valid,
            "evidence_found": found, "mark_before_evidence_check": mark, "mark": final}


def aggregate_marks(marks: List[str]) -> str:
    """複数回の印をまとめる。○ は全回 ○，× は 2 回以上 ×，それ以外は △。"""
    if marks and all(m == MARK_OK for m in marks):
        return MARK_OK
    if sum(1 for m in marks if m == MARK_NG) >= 2:
        return MARK_NG
    return MARK_UNSURE


def route_of(marks: Dict[str, str]) -> str:
    """項目ごとの印（まとめた後）から次の段階を決める。"""
    values = list(marks.values())
    if any(m == MARK_NG for m in values):
        return ROUTE_SPLIT
    if any(m == MARK_UNSURE for m in values):
        return ROUTE_SEARCH
    return ROUTE_DONE


def count_marks(marks: Dict[str, str]) -> Dict[str, int]:
    return {m: sum(1 for v in marks.values() if v == m) for m in (MARK_OK, MARK_UNSURE, MARK_NG)}


def best_candidate(inspections: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """× が最も少なく，同じなら △ が最も少ない候補の点検結果を返す（同じなら先の候補）。"""
    if not inspections:
        return None
    return min(inspections, key=lambda r: (r["counts"][MARK_NG], r["counts"][MARK_UNSURE]))


def confidence(marks: Dict[str, str]) -> float:
    """報告用の確信度: ○ の項目の割合。"""
    return round(sum(1 for m in marks.values() if m == MARK_OK) / len(marks), 3) if marks else 0.0


# --------------------------------------------------------------------------- #
# 実行
# --------------------------------------------------------------------------- #
def judge_once(client, config: AppConfig, item: Dict[str, Any], solution_text: str,
               criteria_version: str = CRITERIA_VERSION) -> Dict[str, Any]:
    """1 つの項目と 1 つの案を 1 回判定する。JSON が読めなければ InspectionError（処理の失敗）。"""
    prompt = build_inspection_prompt(item, solution_text, criteria_version)
    data, tries = chat_json_recorded(client, config, prompt["system"], prompt["user"])
    if not isinstance(data, dict):
        raise InspectionError(
            f"項目 {item['id']} の点検の出力を JSON として読めませんでした（{len(tries)} 回）: "
            f"{tries[-1].get('error', '') if tries else ''}")
    result = mark_from_answers(data, solution_text)
    result["criteria_version"] = criteria_version
    result["json_tries"] = tries
    return result


def inspect_solution(client, config: AppConfig, items: List[Dict[str, Any]], solution_text: str,
                     n_judgments: int = 3, candidate_id: str = "") -> Dict[str, Any]:
    """1 つの案を，すべての項目について n_judgments 回ずつ判定し，印をまとめる。

    config は呼び出し側で for_inspect() を通したものを渡す。
    """
    started = now()
    per_item: List[Dict[str, Any]] = []
    marks: Dict[str, str] = {}
    for item in items:
        judgments = [judge_once(client, config, item, solution_text) for _ in range(n_judgments)]
        mark = aggregate_marks([j["mark"] for j in judgments])
        marks[item["id"]] = mark
        per_item.append({"item_id": item["id"], "kind": item["kind"], "mark": mark,
                         "judgment_marks": [j["mark"] for j in judgments],
                         "judgments": judgments})
    return {"candidate_id": candidate_id, "model": config.model, "n_judgments": n_judgments,
            "criteria_version": CRITERIA_VERSION,
            "marks": marks, "counts": count_marks(marks), "route": route_of(marks),
            "confidence": confidence(marks), "items": per_item,
            "started_at": started, "finished_at": now()}
