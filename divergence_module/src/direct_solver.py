"""
direct_solver.py
================
IR を直接解く段階（S1）。2026-12-06 から試行中の流れ（直接解く → 検索 → 分割）の最初の段階
（docs/research_context.md の「試行中の方針」，docs/23238486_打ち合わせ資料_1130.docx の 5.1）。

    * 入力は IR のレコード全体（S0 で objective_elements と contradiction_sentences を追加したもの）
      だけとする（設計の中心となる考え方 15 の原則）。
    * 解決策の候補を 3 件まで出させる。各候補には，解決の方向性（1〜3 文）と，
      目標の要素・contradiction の文ごとの手立てを書かせる。項目ごとに書かせるのは，
      「書いていない」（×）と「書いたが効くか確かでない」（△）を点検で区別するため。
    * 出力は候補の JSON だけ（IR 全体は出力させない。IRW は問題分割の呼び出しだけが対象）。
    * 直接解いた解決策は，検索語の生成や問題分割には渡さず，記録にだけ残す（考え方 3）。

点検（solution_inspector）に渡す案の文は solution_text() で作り，項目の ID は含めない
（解決策が自分で書いた「どの項目に応えるか」に，点検が引っぱられないようにするため）。
"""

from __future__ import annotations

import json
from typing import Any, Dict, List

from config import AppConfig
from ir_passthrough import chat_json_recorded, now

MAX_CANDIDATES = 3


class DirectSolveError(Exception):
    """直接解く段階を実行できないとき（JSON の再試行切れ，候補が 0 件など。処理の失敗として止める）。"""


SYSTEM_SOLVE = (
    "あなたは，ソフトウェア企画支援の研究で，利用者の問題に対する解決策を考える支援者です。\n"
    "入力は，利用者の問題意識を整理した中間表現（IR）です。IR に書かれた内容を正しいものとして扱い，\n"
    "IR の目標・両立しにくい事柄・利用者の価値観から外れない解決策を考えてください。\n"
    "出力は指定されたJSON形式のみとし，説明文やMarkdownは出力しないでください。"
)


def build_solve_prompt(ir: Dict[str, Any], max_candidates: int = MAX_CANDIDATES) -> Dict[str, str]:
    """S1 の system / user プロンプト。入力は IR の JSON 全体だけ。"""
    ir_text = json.dumps(ir, ensure_ascii=False, indent=2)
    user = f"""# 入力IR
{ir_text}

# 依頼
入力IRの利用者の問題に対する解決策の候補を，{max_candidates}件まで考えてください。
候補どうしは，解決の方向性が異なるものにしてください。

# 手立てを書く項目
- objective_card.objective_elements の各要素（id は G1, G2, … をそのまま使う）。
  内容（content）と達成条件（conditions）のすべてを満たす手立てを書いてください。
- objective_card.contradiction_sentences の各文（配列の順に C1, C2, … と呼ぶ）。
  文に書かれた両側のどちらも損なわない手立てを書いてください。

# 守ること
- 各候補で，すべての項目について手立てを書いてください。
- 手立ては，誰が・いつ・何をするかが分かるように具体的に書いてください。
  「効率化する」「管理する」のような，何をするかが分からない言葉だけで書かないでください。
- 達成条件に数値や時間帯があるときは，それを満たすことが分かるように書いてください。
- IR に書かれた利用者の価値観や避けたいことに反する手立ては書かないでください。
- 手立ての文は，その項目に向けた内容だけで読めるように書いてください（ほかの項目の手立てを参照しない）。

# 出力JSONスキーマ
{{"candidates": [
  {{"candidate_id": "S1",
   "direction": "解決の方向性（1〜3文）",
   "measures": [
     {{"item_id": "G1", "measure": "この項目に向けた手立て"}},
     {{"item_id": "C1", "measure": "この項目に向けた手立て"}}
   ]}}
]}}

# 出力
上記スキーマに従うJSONオブジェクトのみを出力してください。"""
    return {"system": SYSTEM_SOLVE, "user": user}


def _parse_candidates(data: Any, item_ids: List[str],
                      max_candidates: int) -> List[Dict[str, Any]]:
    """LLM の出力を候補の一覧に正規化する。候補 ID は S1, S2, … に振り直す。

    項目の手立ては item_ids の順に並べ直し，書かれていない項目は空文字にする
    （点検で × になる。missing_item_ids に記録する）。IR にない項目の手立ては extra_measures に残す。
    """
    raw_list = data.get("candidates") if isinstance(data, dict) else data
    if not isinstance(raw_list, list):
        return []
    candidates: List[Dict[str, Any]] = []
    for raw in raw_list:
        if not isinstance(raw, dict):
            continue
        by_id: Dict[str, str] = {}
        extra: List[Dict[str, str]] = []
        for m in raw.get("measures") or []:
            if not isinstance(m, dict):
                continue
            iid = str(m.get("item_id") or "").strip()
            text = str(m.get("measure") or "").strip()
            if iid in item_ids and iid not in by_id:
                by_id[iid] = text
            else:
                extra.append({"item_id": iid, "measure": text})
        candidates.append({
            "candidate_id": f"S{len(candidates) + 1}",
            "llm_candidate_id": str(raw.get("candidate_id") or ""),
            "direction": str(raw.get("direction") or "").strip(),
            "measures": [{"item_id": iid, "measure": by_id.get(iid, "")} for iid in item_ids],
            "missing_item_ids": [iid for iid in item_ids if not by_id.get(iid)],
            "extra_measures": extra,
        })
        if len(candidates) >= max_candidates:
            break
    return candidates


def solution_text(candidate: Dict[str, Any]) -> str:
    """点検に渡す案の文。方向性と手立てを並べ，項目の ID は含めない。空の手立ては省く。"""
    lines = [candidate.get("direction", "").strip()]
    for m in candidate.get("measures", []):
        if m.get("measure"):
            lines.append(f"・{m['measure']}")
    return "\n".join(line for line in lines if line)


def solve_directly(client, config: AppConfig, ir: Dict[str, Any], item_ids: List[str],
                   max_candidates: int = MAX_CANDIDATES) -> Dict[str, Any]:
    """S1: IR を直接解き，候補を返す。config は呼び出し側で for_solve() を通したものを渡す。"""
    prompt = build_solve_prompt(ir, max_candidates)
    started = now()
    data, tries = chat_json_recorded(client, config, prompt["system"], prompt["user"])
    if data is None:
        raise DirectSolveError(f"直接解く段階の出力を JSON として読めませんでした（{len(tries)} 回）: "
                               f"{tries[-1].get('error', '') if tries else ''}")
    candidates = _parse_candidates(data, item_ids, max_candidates)
    if not candidates:
        raise DirectSolveError("直接解く段階の出力に解決策の候補がありません。")
    return {"model": config.model, "candidates": candidates, "raw_output": data,
            "json_tries": tries, "started_at": started, "finished_at": now()}
