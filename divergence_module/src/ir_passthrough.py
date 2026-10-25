"""
ir_passthrough.py
=================
IRW（設計の中心となる考え方 15，案B，2026-10-26）の共通処理。

LLM に IR のレコード全体を JSON で渡し，情報を追加した IR 全体を出力させる。
この方式で必要になる次の処理をまとめる（問題分割のプロンプトや分割の処理そのものは
problem_decomposer_v2.py にある）。

* 照合（compare_ir）: 出力が，受け取った IR の全項目を一字一句写しているかを確かめる。
  正規化はしない。配列は順番も一致すること。追加してよい項目以外の増減は不一致とする。
  キーの順番の違いは不一致にせず，key_order_changed として記録だけ残す（JSON のオブジェクトの
  キーには順序がないため。2026-10-26 決定 B）
* JSON の読み込み（load_json_strict）: 同じ階層に同じキーが重なっていたら見つけられるようにする
  （普通の json.loads は後ろの値で黙って上書きする）
* 試行の記録（chat_json_recorded・run_ir_call）: 全試行の生の出力，finish_reason，
  食い違った項目，何回目に一致したかを残す。「IR を写せたか」だけを記録し，
  目標の要素・分割の質の検証（validation）とは分ける
* divergence_log への記録（divergence_log_entry・append_divergence_log）

照合が上限まで一致しなかったときは IRCopyError を送出する。元の値での上書きや，
食い違ったままの使用はしない。
"""

from __future__ import annotations

import datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple

from config import AppConfig
from llm_client import JSON_RETRY_NOTE, LLMError, chat_with_meta, parse_json

# 照合の記録（ir_copy_check.json）の冒頭に置く説明
COPY_CHECK_NOTE = (
    "IRW の照合の記録。LLM の出力が，受け取った IR を一字一句写せたかだけを記録する"
    "（正規化しない。配列は順番も比べる。キーの順番の違いは info に残すだけで不一致にしない）。"
    "目標の要素・分割の質の検証は problem_decomposition.validation にある。"
)

Path = Tuple[Any, ...]


class IRCopyError(Exception):
    """上限まで試しても，出力が入力の IR を写せていなかった（または JSON として読めなかった）。"""


def now() -> str:
    """記録用の時刻（タイムゾーン付き，秒まで）。"""
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


# --------------------------------------------------------------------------- #
# JSON の読み込み
# --------------------------------------------------------------------------- #
class _ObjectWithDuplicates(dict):
    """同じキーが重なっていた JSON オブジェクト。重なったキーと，出てきた値をすべて持つ。"""

    duplicates: Dict[str, List[Any]]


def _pairs_hook(pairs: List[Tuple[str, Any]]) -> dict:
    values: Dict[str, List[Any]] = {}
    for key, value in pairs:
        values.setdefault(key, []).append(value)
    dups = {k: v for k, v in values.items() if len(v) > 1}
    obj: dict = _ObjectWithDuplicates() if dups else {}
    for key, value in pairs:
        obj[key] = value
    if dups:
        obj.duplicates = dups
    return obj


def load_json_strict(text: str) -> Any:
    """LLM の出力を JSON として読む（llm_client.parse_json と同じ救済をする）。

    重なったキーがあったオブジェクトは _ObjectWithDuplicates になり，compare_ir が
    duplicate_key として記録する。読めなければ LLMError。
    IR は JSON オブジェクトなので，オブジェクト以外も読めなかったものとして扱う
    （parse_json は，途中で切れたオブジェクトの中の配列だけを取り出して返すことがあるため）。
    """
    data = parse_json(text, object_pairs_hook=_pairs_hook)
    if not isinstance(data, dict):
        raise LLMError("出力が JSON オブジェクトではありません（途中で切れた可能性があります）。")
    return data


def to_plain(value: Any) -> Any:
    """load_json_strict の結果を，普通の dict / list だけの値に戻す。"""
    if isinstance(value, dict):
        return {k: to_plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [to_plain(v) for v in value]
    return value


# --------------------------------------------------------------------------- #
# 照合
# --------------------------------------------------------------------------- #
def format_path(path: Sequence[Any]) -> str:
    """場所を「objective_card.problem_root_explanation[2]」の形にする。最上位は「（全体）」。"""
    out = ""
    for p in path:
        if isinstance(p, int):
            out += f"[{p}]"
        else:
            out += ("." if out else "") + str(p)
    return out or "（全体）"


def json_kind(value: Any) -> str:
    """JSON の型の名前。Python では 1 == 1.0 == True になるので，型を分けて比べるために使う。"""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def compare_ir(expected: Any, actual: Any,
               allowed_additions: Sequence[Sequence[str]]) -> Dict[str, Any]:
    """出力（actual）が，受け取った IR（expected）を一字一句写しているかを確かめる。

    比べ方:
      * 型は JSON の型で比べる（integer と number と boolean は別の型）
      * 文字列・数値・真偽値・null は完全に一致すること（空白・全角と半角・改行の違いも不一致）
      * 配列は長さと各要素を順番どおりに比べる
      * オブジェクトはキーの集合が一致したうえで値を比べる。allowed_additions の場所に
        あるキーだけは，expected になくてもよい（追加してよい項目）
      * 同じ階層に同じキーが重なっていたら不一致（duplicate_key）
      * キーの順番の違いは不一致にせず，info に key_order_changed として残す
    追加してよい項目が出力にないときは addition_missing として不一致に数える。

    不一致 1 件の形: {"path", "kind", "expected", "actual"}
      kind: changed（値が違う）/ type（型が違う）/ missing（expected にあって出力にない）/
            extra（追加してよい項目以外の増加）/ duplicate_key（actual は出てきた値すべて）/
            addition_missing（追加してよい項目がない）
    """
    allowed = {tuple(a) for a in allowed_additions}
    mismatches: List[Dict[str, Any]] = []
    info: List[Dict[str, Any]] = []
    present: List[str] = []

    def add(path: Path, kind: str, exp: Any, act: Any) -> None:
        mismatches.append({"path": format_path(path), "kind": kind, "expected": exp, "actual": act})

    def walk(exp: Any, act: Any, path: Path) -> None:
        if json_kind(exp) != json_kind(act):
            add(path, "type", exp, act)
            return
        if isinstance(exp, dict):
            for key, values in getattr(act, "duplicates", {}).items():
                add(path + (key,), "duplicate_key", exp.get(key), values)
            for key in exp:
                if key in act:
                    walk(exp[key], act[key], path + (key,))
                else:
                    add(path + (key,), "missing", exp[key], None)
            for key in act:
                if key in exp:
                    continue
                if path + (key,) in allowed:
                    present.append(format_path(path + (key,)))
                else:
                    add(path + (key,), "extra", None, act[key])
            exp_order = [k for k in exp if k in act]
            act_order = [k for k in act if k in exp]
            if exp_order != act_order:
                info.append({"path": format_path(path), "kind": "key_order_changed",
                             "expected": exp_order, "actual": act_order})
        elif isinstance(exp, list):
            for i in range(max(len(exp), len(act))):
                if i >= len(act):
                    add(path + (i,), "missing", exp[i], None)
                elif i >= len(exp):
                    add(path + (i,), "extra", None, act[i])
                else:
                    walk(exp[i], act[i], path + (i,))
        elif exp != act:
            add(path, "changed", exp, act)

    walk(expected, actual, ())
    for a in sorted(allowed):
        if format_path(a) not in present:
            add(a, "addition_missing", None, None)
    return {"copy_ok": not mismatches, "mismatches": mismatches, "info": info,
            "additions_present": present}


# --------------------------------------------------------------------------- #
# 試行の記録
# --------------------------------------------------------------------------- #
def chat_json_recorded(client, config: AppConfig, system: str,
                       user: str) -> Tuple[Optional[Any], List[Dict[str, Any]]]:
    """llm_client.chat_json と同じ再試行で JSON を得て，応答ごとの記録も返す。

    JSON として読めなかったときの再試行（max_json_retries）と追記する文は chat_json と同じ。
    読めなければ (None, 記録) を返す。記録 1 件: 時刻・生の出力・finish_reason・
    応答のモデル・usage・JSON として読めたか（読めなければ理由）。
    """
    tries: List[Dict[str, Any]] = []
    cur_user = user
    for _ in range(max(1, config.max_json_retries + 1)):
        rec: Dict[str, Any] = {"started_at": now()}
        tries.append(rec)
        try:
            res = chat_with_meta(client, config, system, cur_user, force_json=True)
        except LLMError as exc:
            rec.update(finished_at=now(), raw=None, json_ok=False, error=str(exc))
            cur_user = user + JSON_RETRY_NOTE
            continue
        rec.update(finished_at=now(), raw=res.content, finish_reason=res.finish_reason,
                   response_model=res.model, usage=res.usage)
        try:
            data = load_json_strict(res.content)
        except LLMError as exc:
            rec.update(json_ok=False, error=str(exc))
            cur_user = user + JSON_RETRY_NOTE
            continue
        rec["json_ok"] = True
        return data, tries
    return None, tries


def run_ir_call(client, config: AppConfig, system: str, user: str, expected: Dict[str, Any],
                allowed_additions: Sequence[Sequence[str]], process: str,
                copy_check: Dict[str, Any]) -> Dict[str, Any]:
    """IR 全体を出力させる呼び出しを行い，照合して，一致した出力を返す。

    一致するまで最大 (ir_copy_max_retries + 1) 回試す。再試行では同じプロンプトをそのまま送る
    （食い違った箇所は LLM に伝えない。伝えると別のプロンプトを試すことになるため）。
    記録は copy_check["calls"] に追加していく（途中で失敗しても，そこまでの記録が残る）。
    上限まで一致しない，または JSON として読めないときは IRCopyError。
    """
    record: Dict[str, Any] = {
        "process": process,
        "model": config.model,
        "allowed_additions": [format_path(a) for a in allowed_additions],
        "ok": False, "success_attempt": None,
        "started_at": now(), "finished_at": None,
        "attempts": [],
    }
    copy_check.setdefault("calls", []).append(record)
    limit = max(1, config.ir_copy_max_retries + 1)
    for attempt in range(1, limit + 1):
        data, tries = chat_json_recorded(client, config, system, user)
        att: Dict[str, Any] = {"attempt": attempt, "json_tries": tries}
        record["attempts"].append(att)
        if data is None:
            record["finished_at"] = now()
            raise IRCopyError(
                f"{process}: 出力を JSON として読めませんでした（{len(tries)} 回）: "
                f"{tries[-1].get('error', '')}")
        att.update(compare_ir(expected, data, allowed_additions))
        if att["copy_ok"]:
            record.update(ok=True, success_attempt=attempt, finished_at=now())
            return to_plain(data)
    record["finished_at"] = now()
    last = record["attempts"][-1]["mismatches"]
    raise IRCopyError(
        f"{process}: {limit} 回試しても，入力の IR を一字一句写せませんでした"
        f"（最後の試行の不一致 {len(last)} 件。例: {last[0]['path']}（{last[0]['kind']}））。"
        "詳細は ir_copy_check.json を見てください。")


def new_copy_check(config: AppConfig) -> Dict[str, Any]:
    """照合の記録（ir_copy_check.json の中身）の入れ物を作る。"""
    return {"note": COPY_CHECK_NOTE, "ir_copy_max_retries": config.ir_copy_max_retries,
            "max_json_retries": config.max_json_retries, "calls": []}


# --------------------------------------------------------------------------- #
# divergence_log
# --------------------------------------------------------------------------- #
def divergence_log_entry(process: str, by: str, added: List[str],
                         call_record: Optional[Dict[str, Any]] = None,
                         started_at: str = "", finished_at: str = "",
                         modified: Optional[List[str]] = None,
                         removed: Optional[List[str]] = None) -> Dict[str, Any]:
    """divergence_log の 1 件。LLM の呼び出しなら call_record（run_ir_call の記録）から埋める。

    項目: 処理名・誰が追加したか（llm / code）・追加した項目の場所・モデル・試行回数・時刻。
    コードの後処理では，追加（added）と分けて，LLM の出力を書き換えた場所（modified）と，
    正規化で除いた場所（removed）も記録する（None なら項目を作らない）。
    """
    entry: Dict[str, Any] = {"process": process, "by": by, "added": added}
    if modified is not None:
        entry["modified"] = modified
    if removed is not None:
        entry["removed"] = removed
    if call_record is not None:
        response_models = [t.get("response_model") for a in call_record["attempts"]
                           for t in a["json_tries"] if t.get("response_model")]
        entry["model"] = {"requested": call_record.get("model"),
                          "response": response_models[-1] if response_models else None}
        entry["attempts"] = len(call_record["attempts"])
        entry["success_attempt"] = call_record["success_attempt"]
        started_at = started_at or call_record["started_at"]
        finished_at = finished_at or call_record["finished_at"]
    entry["started_at"] = started_at
    entry["finished_at"] = finished_at
    return entry


def append_divergence_log(ir: Dict[str, Any], entries: List[Dict[str, Any]]) -> None:
    """IR の最上位の divergence_log（なければ作る）に記録を足す。既存の log は変えない。"""
    log = ir.get("divergence_log")
    if not isinstance(log, list):
        log = []
        ir["divergence_log"] = log
    log.extend(entries)
