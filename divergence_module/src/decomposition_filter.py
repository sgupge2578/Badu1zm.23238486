"""
decomposition_filter.py
=======================
問題分割のフィルター（6要件。docs/research_context.md の「8要件の位置づけの変更」
「7要件・6要件への変更」「開発の前に決めたこと」）。2026-12-21〜。

明らかに論外なものだけを弾くための判定であり，分割の質を測るものではない。
弾いた部分問題の作り直し・足りない部分問題の追加は subproblem_rebuilder が行い，
全体の流れ（作り直しの回数，使えない分割軸，分割のやり直し）は run_filter が行う。

    要件①（目標の要素 1 つ。S3 で判定する）: LLM（J1 の文面）。条件・様子だけなら論外
    プログラム（部分問題 1 つ）:
        ⑥ 引用: problem・objective・contradiction の引用が元の IR の同じ項目の本文にない，
           ir_evidence の引用が指定の項目にない，contradiction の引用が文の一覧の文と一致しない
        ④ 境界: 扱うこと・扱わないことのどちらかが 0 項目，または同じ文字列が両方にある
        ② 存在しない目標の要素の ID が割り当てられている
    プログラム（分割軸 1 つ）:
        ② 割り当てのない目標の要素がある → それを扱う部分問題を加える
        ⑥ どの部分問題も引用していない contradiction の文がある → それを扱う部分問題を加える
        件数: 通常の部分問題が 2〜6 件の外 → その分割軸は使わない
    LLM（部分問題 1 つ。予備判定の E6・E7 の文面）:
        ③ 元の IR とほぼ同じ（almost_whole）／何を調べるか決まらない（unclear）なら論外

文字列の照合は空白・改行を除いて比べる。LLM の判定は n 回行い，論外が reject_min 回以上の
ときだけ弾く（既定は 3 回中 3 回。指導教員に確認中の案）。読めなかった判定は論外に数えない。
判定の入力は，判定に必要な項目だけを IR から抜き出したものとする（IR の全体は渡さない）。
統合課題（subproblem_type=integration）はフィルターの対象にしない（後段にも渡さない）。
同じ分割軸のほぼ同じ部分問題の判定（E8）は除外に使わないので，ここでは行わない（手順4で使う）。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from config import AppConfig
from ir_passthrough import chat_json_recorded, now
from models import ObjectiveCard
from problem_decomposer import MAX_SUBPROBLEMS, MIN_SUBPROBLEMS
from problem_decomposer_v2 import _item_parts, _sentence_key, _squash

# --------------------------------------------------------------------------- #
# 判定のプロンプト（予備判定 experiments/decomposition_8req/pilot/prompts.md の文面のまま）
# --------------------------------------------------------------------------- #
JUDGE_SYSTEM = ("あなたは，ソフトウェア企画支援の研究で，問題分割の出力を判定する評価者です。"
                "与えられた判定の基準だけに従って判定してください。基準にない観点（文章のうまさ，"
                "分け方の良し悪し，内容の正しさなど）は考えないでください。出力は指定されたJSON形式のみとし，"
                "説明文やMarkdownは出力しないでください。")

PROMPT_J1 = """# 判定の対象
ある利用者が達成したい状態（objective）を，要素に分けたもののうちの1つです。

- 内容: {content}
- 原文からの引用: {quotes}

# 判定の基準
この要素が，次のどちらに当たるかを判定してください。

- target（達成する対象を含む）: 内容から「何をどうする」「何がどうなる」が読み取れる。行為や成果（何かを確保する，何かを作る，何かを届ける，など）が書かれている。
- condition_only（条件・様子だけ）: 内容が，時間帯・期間・数量・回数・場所・対象の限定（例: 毎週，3回まで，窓口で），程度や様子（例: 丁寧に，すばやく），それだけでは中身のない表現（例: 〜できる状態）だけでできていて，行為や成果が書かれていない。

内容に行為や成果が1つでも書かれていれば target としてください。引用は，内容の意味を確かめるためだけに使ってください。

# 出力JSONスキーマ
{"label": "target または condition_only", "evidence": "判定の根拠となる部分を，内容からそのまま引用した文字列（target なら行為や成果を表す部分，condition_only なら内容全体）", "reason": "判定の理由（1文）"}"""

PROMPT_E6 = """# 判定の対象
ある利用者の問題（元のIR）と，それを分けてできた部分問題の1つです。

## 元のIR
- problem: {ir_problem}
- objective: {ir_objective}
- contradiction: {ir_contradiction}

## 部分問題
{sp}

# 判定の基準
部分問題が，元のIRの全体をほぼ言い換えただけのものか，元のIRの一部に絞ったものかを判定してください。

- 元のIRの「主な内容」とは，problem・objective・contradiction に書かれた，課題・達成したい目標・両立しにくい事柄のことです。時間帯や利用者の属性などの前提は，主な内容に数えません。
- 部分問題の「扱う範囲」は，説明・problem・objective・扱うことで判断してください。扱わないことに書かれた内容は，扱う範囲に含めません。引用は，内容の出どころを確かめるためだけに使ってください。

- almost_whole（ほぼ同じ）: 元のIRの主な内容のほとんどすべてが部分問題の扱う範囲に含まれており，元のIRより範囲が絞られていない。
- part（一部を扱う）: 元のIRの主な内容のうち，部分問題の扱う範囲に含まれていないものが1つ以上ある。

# 出力JSONスキーマ
{"label": "almost_whole または part", "missing": ["part の場合は，部分問題の扱う範囲に含まれていない主な内容を，元のIRからそのまま引用した文字列（almost_whole の場合は空配列）"], "reason": "判定の理由（1文）"}"""

PROMPT_E7 = """# 判定の対象
ある利用者の問題を，文献・特許の調査のために分けてできた部分問題の1つです。

{sp}

# 判定の基準
この部分問題だけを渡された調査者が，何について文献・特許を調べればよいかを決められるかを判定してください。

- 調べる対象（どのような人・場面・行為・事柄か）と，探す知見（要因，方法，効果，関係など）の両方が，説明・検索意図・扱うことから読み取れるかを見てください。
- 部分問題の課題として妥当か，調べて役に立ちそうかは判定しないでください。

- clear（調査の単位として成立する）: 調べる対象と探す知見の両方が読み取れ，1つのまとまった調査の主題になっている。
- unclear（何を調べればよいか決まらない）: 調べる対象か探す知見のどちらかが読み取れない。または，時間帯や程度などの条件だけで中身がない，扱うことが互いに関係のない事柄の寄せ集めになっているなど，1つの調査の主題にならない。

# 出力JSONスキーマ
{"label": "clear または unclear", "research_target": "clear の場合は，調べる対象と探す知見を1文で書いたもの（unclear の場合は空文字）", "evidence": "判定の根拠となる部分を，部分問題からそのまま引用した文字列", "reason": "判定の理由（1文）"}"""

# 判定ごとの（プロンプト，選択肢，論外とする選択肢，要件）
JUDGES: Dict[str, Tuple[str, Tuple[str, ...], str, str]] = {
    "J1": (PROMPT_J1, ("target", "condition_only"), "condition_only", "①"),
    "E6": (PROMPT_E6, ("almost_whole", "part"), "almost_whole", "③"),
    "E7": (PROMPT_E7, ("clear", "unclear"), "unclear", "③"),
}
JUDGE_LABEL_RETRIES = 2          # 選択肢にないラベルが返ったときの再試行の回数
N_JUDGMENTS = 3
REJECT_MIN = 3                   # n 回のうち何回論外なら弾くか（指導教員に確認中: 3 回中 3 回）

# 弾く理由の種類
KIND_QUOTE = "quote_not_in_ir"
KIND_SENTENCE = "contradiction_not_sentence"
KIND_SCOPE_EMPTY = "scope_empty"
KIND_SCOPE_SAME = "scope_same_text"
KIND_UNKNOWN_GOAL = "unknown_goal_ids"
KIND_ALMOST_WHOLE = "almost_whole"
KIND_UNCLEAR = "unclear"
REASON_TEXT = {
    KIND_QUOTE: "引用が元のIRの指定の項目にない",
    KIND_SENTENCE: "contradiction の引用が，contradiction_sentences の文と一致しない",
    KIND_SCOPE_EMPTY: "扱うこと（scope_in）か扱わないこと（scope_out）が空",
    KIND_SCOPE_SAME: "同じ文字列が扱うことと扱わないことの両方にある",
    KIND_UNKNOWN_GOAL: "存在しない目標の要素の ID が goal_elements にある",
    KIND_ALMOST_WHOLE: "元のIRの主な内容をほぼすべて扱っており，範囲が絞られていない",
    KIND_UNCLEAR: "何について文献・特許を調べればよいかが決まらない",
}
REQUIREMENT_OF = {KIND_QUOTE: "⑥", KIND_SENTENCE: "⑥", KIND_SCOPE_EMPTY: "④", KIND_SCOPE_SAME: "④",
                  KIND_UNKNOWN_GOAL: "②", KIND_ALMOST_WHOLE: "③", KIND_UNCLEAR: "③"}


def _fill(template: str, values: Dict[str, str]) -> str:
    out = template
    for k, v in values.items():
        out = out.replace("{" + k + "}", v)
    return out


# --------------------------------------------------------------------------- #
# 表示（予備判定の common_view.render_subproblem と同じ形）
# --------------------------------------------------------------------------- #
def _quoted(quotes: List[str]) -> str:
    return "".join(f"「{q}」" for q in quotes) if quotes else "（なし）"


def _list(items: List[str]) -> str:
    return "\n".join(f"  - {x}" for x in items) if items else "  （なし）"


def scope_out_texts(sp) -> List[str]:
    return [getattr(it, "content", str(it)) for it in sp.scope_out]


def render_subproblem(sp) -> str:
    """判定に見せる部分問題（ID・目標の要素の ID・根拠の引用は見せない）。"""
    return "\n".join([
        f"- 名前: {sp.name}",
        f"- 説明: {sp.description}",
        f"- 検索意図: {sp.search_intent}",
        f"- problem: {sp.problem.content}（引用: {_quoted(sp.problem.quotes)}）",
        f"- objective: {sp.objective.content}（引用: {_quoted(sp.objective.quotes)}）",
        f"- contradiction の引用: {_quoted(sp.contradiction.quotes)}",
        "- 扱うこと:\n" + _list(sp.scope_in),
        "- 扱わないこと:\n" + _list(scope_out_texts(sp)),
    ])


# --------------------------------------------------------------------------- #
# LLM の判定
# --------------------------------------------------------------------------- #
def judge_once(client, config: AppConfig, judge: str, values: Dict[str, str]) -> Dict[str, Any]:
    """1 回判定する。ラベルが選択肢にない・JSON が読めないときは再試行し，だめなら label=None。"""
    template, labels, _, _ = JUDGES[judge]
    user = _fill(template, values)
    tries: List[Dict[str, Any]] = []
    out: Dict[str, Any] = {"judge": judge, "label": None, "output": None}
    for _ in range(JUDGE_LABEL_RETRIES + 1):
        data, json_tries = chat_json_recorded(client, config, JUDGE_SYSTEM, user)
        tries.extend(json_tries)
        if isinstance(data, dict):
            out["output"] = data
            label = str(data.get("label") or "").strip()
            if label in labels:
                out["label"] = label
                break
    out["json_tries"] = tries
    return out


def judge_n(client, config: AppConfig, judge: str, values: Dict[str, str],
            n: int = N_JUDGMENTS, reject_min: int = REJECT_MIN) -> Dict[str, Any]:
    """n 回判定し，論外が reject_min 回以上なら rejected=True。"""
    reject_label = JUDGES[judge][2]
    js = [judge_once(client, config, judge, values) for _ in range(n)]
    labels = [j["label"] for j in js]
    n_reject = sum(1 for x in labels if x == reject_label)
    return {"judge": judge, "requirement": JUDGES[judge][3], "labels": labels, "n_reject": n_reject,
            "rejected": n_reject >= reject_min, "judgments": js}


def judge_goal_elements(ir: Dict[str, Any], client, config: AppConfig,
                        n: int = N_JUDGMENTS, reject_min: int = REJECT_MIN) -> Dict[str, Any]:
    """要件①: 目標の要素ごとに J1 で判定する。config は全体の設定（for_filter() はここで通す）。"""
    fcfg = config.for_filter()
    started = now()
    rows: List[Dict[str, Any]] = []
    for el in ir["objective_card"].get("objective_elements") or []:
        if not isinstance(el, dict):
            continue
        quotes = [str(q) for q in (el.get("quotes") or [])]
        values = {"content": str(el.get("content") or ""), "quotes": " ／ ".join(quotes) or "（なし）"}
        res = judge_n(client, fcfg, "J1", values, n, reject_min)
        res["element_id"] = str(el.get("id") or "")
        rows.append(res)
    return {"model": fcfg.model, "n_judgments": n, "reject_min": reject_min, "elements": rows,
            "condition_only_ids": [r["element_id"] for r in rows if r["rejected"]],
            "target_ids": [r["element_id"] for r in rows if not r["rejected"]],
            "started_at": started, "finished_at": now()}


# --------------------------------------------------------------------------- #
# プログラムの判定
# --------------------------------------------------------------------------- #
def is_regular(sp) -> bool:
    return not getattr(sp, "is_integration", False)


def program_check_subproblem(sp, card: ObjectiveCard, sentences: List[str],
                             goal_ids: List[str]) -> List[Dict[str, Any]]:
    """部分問題 1 つをプログラムで確かめ，弾く理由の一覧を返す（空なら通る）。"""
    parts = _item_parts(card)
    items = {k: t + e for k, (t, e) in parts.items()}
    reasons: List[Dict[str, Any]] = []

    def add(kind: str, detail: Any) -> None:
        reasons.append({"kind": kind, "requirement": REQUIREMENT_OF[kind], "text": REASON_TEXT[kind],
                        "detail": detail, "by": "code"})

    bad_quotes: List[Dict[str, str]] = []
    for name in ("problem", "objective", "contradiction"):
        for q in getattr(sp, name).quotes:
            key = _squash(q)
            if not key or key not in parts[name][0]:
                bad_quotes.append({"field": name, "quote": q})
    for ev in sp.ir_evidence:
        key = _squash(ev.quote)
        if not key or key not in items.get(ev.ir_item, ""):
            bad_quotes.append({"field": f"ir_evidence({ev.ir_item})", "quote": ev.quote})
    if bad_quotes:
        add(KIND_QUOTE, bad_quotes)
    keys = {_sentence_key(s) for s in sentences}
    bad_sent = [q for q in sp.contradiction.quotes if _sentence_key(q) not in keys]
    if bad_sent:
        add(KIND_SENTENCE, bad_sent)

    outs = [t for t in scope_out_texts(sp) if t.strip()]
    ins = [t for t in sp.scope_in if t.strip()]
    if not ins or not outs:
        add(KIND_SCOPE_EMPTY, {"scope_in": len(ins), "scope_out": len(outs)})
    same = sorted({_squash(t) for t in ins} & {_squash(t) for t in outs})
    if same:
        add(KIND_SCOPE_SAME, same)

    unknown = [g for g in sp.goal_elements if g not in goal_ids]
    if unknown:
        add(KIND_UNKNOWN_GOAL, unknown)
    return reasons


def pattern_gaps(pattern, goal_ids: List[str], sentences: List[str]) -> Dict[str, List[str]]:
    """分割軸 1 つで足りないもの（② 割り当てのない目標の要素，⑥ 引用されていない文）。"""
    regs = [sp for sp in pattern.subproblems if is_regular(sp)]
    assigned = {g for sp in regs for g in sp.goal_elements}
    cited = {_sentence_key(q) for sp in regs for q in sp.contradiction.quotes}
    return {"unassigned_goals": [g for g in goal_ids if g not in assigned],
            "uncited_sentences": [s for s in sentences if _sentence_key(s) not in cited]}


def count_ok(pattern) -> bool:
    n = sum(1 for sp in pattern.subproblems if is_regular(sp))
    return MIN_SUBPROBLEMS <= n <= MAX_SUBPROBLEMS


def llm_check_subproblem(sp, card: ObjectiveCard, client, fcfg: AppConfig,
                         n: int = N_JUDGMENTS, reject_min: int = REJECT_MIN
                         ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """③ を LLM で判定する（E6・E7）。(弾く理由, 判定の記録) を返す。fcfg は for_filter() 済み。"""
    view = render_subproblem(sp)
    records = [
        judge_n(client, fcfg, "E6", {"ir_problem": card.problem, "ir_objective": card.objective,
                                     "ir_contradiction": card.contradiction, "sp": view}, n, reject_min),
        judge_n(client, fcfg, "E7", {"sp": view}, n, reject_min),
    ]
    reasons: List[Dict[str, Any]] = []
    for rec, kind in zip(records, (KIND_ALMOST_WHOLE, KIND_UNCLEAR)):
        if rec["rejected"]:
            reasons.append({"kind": kind, "requirement": REQUIREMENT_OF[kind], "text": REASON_TEXT[kind],
                            "detail": [str((j.get("output") or {}).get("reason") or "")
                                       for j in rec["judgments"]],
                            "by": "llm"})
    return reasons, records


def check_subproblem(sp, card: ObjectiveCard, sentences: List[str], goal_ids: List[str],
                     client, fcfg: AppConfig, n: int = N_JUDGMENTS,
                     reject_min: int = REJECT_MIN) -> Dict[str, Any]:
    """部分問題 1 つを確かめる。プログラムで弾いたものは LLM で判定しない（作り直すので）。"""
    reasons = program_check_subproblem(sp, card, sentences, goal_ids)
    records: List[Dict[str, Any]] = []
    if not reasons:
        reasons, records = llm_check_subproblem(sp, card, client, fcfg, n, reject_min)
    return {"subproblem_id": sp.subproblem_id, "passed": not reasons, "reasons": reasons,
            "llm_judgments": records}


def summarize_reasons(reasons: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """作り直しの呼び出しに渡す理由（IR の divergence_log に書く形）。判定の生の記録は含めない。"""
    return [{"requirement": r["requirement"], "kind": r["kind"], "text": r["text"], "detail": r["detail"]}
            for r in reasons]
