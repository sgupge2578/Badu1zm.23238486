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

検索の段階（S2）の解き直しでは，同じプロンプトに文献から得たアイデアの種の節を加える
（seeds。IR に項目を追加する呼び出しではないので，種はプロンプトの節として渡す）。

点検（solution_inspector）に渡す案の文は solution_text() で作り，項目の ID は含めない
（解決策が自分で書いた「どの項目に応えるか」に，点検が引っぱられないようにするため）。
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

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


def _format_seeds(seeds: List[Dict[str, Any]]) -> str:
    """解き直しに渡すアイデアの種の節。どの項目の検索で得た文献かを添える。"""
    lines = []
    for sd in seeds:
        lines.append(f"- source_id: {sd['source_id']}（項目 {sd['item_id']} の検索で得た文献）\n"
                     f"  文献名: {sd.get('source_title', '')}\n"
                     f"  アイデアの種: {sd['idea_seed']}")
    return "\n".join(lines)


def build_solve_prompt(ir: Dict[str, Any], max_candidates: int = MAX_CANDIDATES,
                       seeds: Optional[List[Dict[str, Any]]] = None) -> Dict[str, str]:
    """S1 の system / user プロンプト。入力は IR の JSON 全体だけ。

    seeds（S2 の解き直し）を渡すと，文献から得たアイデアの種の節と，その使い方の指示を加え，
    出力スキーマに used_source_ids を足す。seeds が None なら S1 と同じ文字列。
    """
    ir_text = json.dumps(ir, ensure_ascii=False, indent=2)
    seed_section = ""
    seed_rule = ""
    seed_schema = ""
    if seeds is not None:
        seed_section = f"""
# 文献から得たアイデアの種
入力IRの項目ごとに文献データベースを検索し，得た文献から作ったアイデアの種です。
{_format_seeds(seeds) if seeds else "（なし）"}
"""
        seed_rule = ("- アイデアの種は発想の材料として使い，そのまま写さないでください。"
                     "使った種の source_id を，候補ごとに used_source_ids に入れてください。\n"
                     "- アイデアの種が IR の内容と食い違うときは，IR を優先してください。\n")
        seed_schema = '\n   "used_source_ids": ["使った種の source_id"],'
    user = f"""# 入力IR
{ir_text}
{seed_section}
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
{seed_rule}
# 出力JSONスキーマ
{{"candidates": [
  {{"candidate_id": "S1",
   "direction": "解決の方向性（1〜3文）",{seed_schema}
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
            "used_source_ids": [str(x).strip() for x in raw.get("used_source_ids") or []
                                if str(x).strip()],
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
                   max_candidates: int = MAX_CANDIDATES,
                   seeds: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """S1: IR を直接解き，候補を返す。config は呼び出し側で for_solve() を通したものを渡す。

    seeds を渡すと S2 の解き直しになる（build_solve_prompt）。
    """
    prompt = build_solve_prompt(ir, max_candidates, seeds)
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


# --------------------------------------------------------------------------- #
# 元の IR を直接解く形（2026-12-07 の改訂案。docs/research_context.md の「流れの改訂案」）
# --------------------------------------------------------------------------- #
# 上の形（S0 の後の IR を渡し，項目ごとに手立てを書かせる）は，点検のものさし（点検の項目）を
# 解く側に見せることになり（考え方 12 と同じ問題），目標の要素ごとに解くことは問題分割の
# 目標要素別の軸と同じになっていた。改訂案では，IR ファイルのレコードを加工せずに渡し，
# 項目の一覧や項目ごとの欄は与えない。候補は方向性と手立ての並び（項目の ID なし）にする。
# 上の形は比較のために残す（direct_solve_flow の mode="items"）。

def _format_seeds_raw(seeds: List[Dict[str, Any]]) -> str:
    """解き直しに渡すアイデアの種の節（どの項目の検索で得たかは書かない。点検の項目を見せないため）。"""
    lines = []
    for sd in seeds:
        lines.append(f"- source_id: {sd['source_id']}\n"
                     f"  文献名: {sd.get('source_title', '')}\n"
                     f"  アイデアの種: {sd['idea_seed']}")
    return "\n".join(lines)


def build_raw_solve_prompt(ir: Dict[str, Any], max_candidates: int = MAX_CANDIDATES,
                           seeds: Optional[List[Dict[str, Any]]] = None) -> Dict[str, str]:
    """元の IR を直接解く system / user プロンプト。入力は IR の JSON 全体だけ（加工しない）。

    seeds（S2 の解き直し）を渡すと，アイデアの種の節と使い方の指示を加え，used_source_ids を足す。
    """
    ir_text = json.dumps(ir, ensure_ascii=False, indent=2)
    seed_section = ""
    seed_rule = ""
    seed_schema = ""
    if seeds is not None:
        seed_section = f"""
# 文献から得たアイデアの種
入力IRの問題について文献データベースを検索し，得た文献から作ったアイデアの種です。
{_format_seeds_raw(seeds) if seeds else "（なし）"}
"""
        seed_rule = ("- アイデアの種は発想の材料として使い，そのまま写さないでください。"
                     "使った種の source_id を，候補ごとに used_source_ids に入れてください。\n"
                     "- アイデアの種が IR の内容と食い違うときは，IR を優先してください。\n")
        seed_schema = '\n   "used_source_ids": ["使った種の source_id"],'
    user = f"""# 入力IR
{ir_text}
{seed_section}
# 依頼
入力IRの利用者の問題に対する解決策の候補を，{max_candidates}件まで考えてください。
候補どうしは，解決の方向性が異なるものにしてください。

# 守ること
- 解決策は，解決の方向性と，それを実行するための手立ての並びで書いてください。
- 手立ては，誰が・いつ・何をするかが分かるように具体的に書いてください。
  「効率化する」「管理する」のような，何をするかが分からない言葉だけで書かないでください。
- IR に数値や時間帯が書かれているときは，それに合うように書いてください。
- IR に書かれた利用者の価値観や避けたいことに反する手立ては書かないでください。
{seed_rule}
# 出力JSONスキーマ
{{"candidates": [
  {{"candidate_id": "S1",
   "direction": "解決の方向性（1〜3文）",{seed_schema}
   "measures": ["手立て", "手立て"]
  }}
]}}

# 出力
上記スキーマに従うJSONオブジェクトのみを出力してください。"""
    return {"system": SYSTEM_SOLVE, "user": user}


def _parse_raw_candidates(data: Any, max_candidates: int, prefix: str = "S") -> List[Dict[str, Any]]:
    """元の IR を解いた出力を候補の一覧に正規化する。候補 ID は prefix1, prefix2, … に振り直す。

    手立ては項目の ID を持たない（item_id は空文字）。solution_text() でそのまま案の文にできる。
    手立てが dict で返ったときは measure の値を使う。
    """
    raw_list = data.get("candidates") if isinstance(data, dict) else data
    if not isinstance(raw_list, list):
        return []
    candidates: List[Dict[str, Any]] = []
    for raw in raw_list:
        if not isinstance(raw, dict):
            continue
        measures = []
        for m in raw.get("measures") or []:
            text = str(m.get("measure") or "") if isinstance(m, dict) else str(m or "")
            if text.strip():
                measures.append({"item_id": "", "measure": text.strip()})
        direction = str(raw.get("direction") or "").strip()
        if not direction and not measures:
            continue
        candidates.append({
            "candidate_id": f"{prefix}{len(candidates) + 1}",
            "llm_candidate_id": str(raw.get("candidate_id") or ""),
            "direction": direction,
            "measures": measures,
            "used_source_ids": [str(x).strip() for x in raw.get("used_source_ids") or []
                                if str(x).strip()],
        })
        if len(candidates) >= max_candidates:
            break
    return candidates


def solve_raw(client, config: AppConfig, ir: Dict[str, Any], max_candidates: int = MAX_CANDIDATES,
              seeds: Optional[List[Dict[str, Any]]] = None, prefix: str = "S") -> Dict[str, Any]:
    """元の IR を直接解き，候補を返す。config は for_solve() 済みを渡す。

    seeds を渡すと S2 の解き直しになる。prefix は候補 ID の頭（S1 は "S"，S2 の解き直しは "R"）。
    """
    prompt = build_raw_solve_prompt(ir, max_candidates, seeds)
    started = now()
    data, tries = chat_json_recorded(client, config, prompt["system"], prompt["user"])
    if data is None:
        raise DirectSolveError(f"直接解く段階の出力を JSON として読めませんでした（{len(tries)} 回）: "
                               f"{tries[-1].get('error', '') if tries else ''}")
    candidates = _parse_raw_candidates(data, max_candidates, prefix)
    if not candidates:
        raise DirectSolveError("直接解く段階の出力に解決策の候補がありません。")
    return {"model": config.model, "mode": "raw", "candidates": candidates, "raw_output": data,
            "json_tries": tries, "started_at": started, "finished_at": now()}
