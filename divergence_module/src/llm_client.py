"""
llm_client.py
=============
（指定構成への小さな追加モジュール）

OpenAI 互換 API の呼び出しと、LLM 出力からの堅牢な JSON 抽出を 1 か所に集約する。
keyword_generator / idea_seed_extractor / idea_generator から再利用される。

* APIキーが無い場合は LLM を呼ばない（呼び出し側でルールベースへフォールバック）
* JSON 出力はコードフェンス除去・最外括弧抽出・再試行で落ちにくくする
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from config import AppConfig


class LLMError(Exception):
    """LLM 呼び出し / JSON パースに関する例外。"""


def build_client(config: AppConfig):
    """OpenAI 互換クライアントを生成する。API キーが無ければ None。

    base_url を設定に含めることで、OpenAI 本家だけでなく Amazon Bedrock などの
    OpenAI 互換エンドポイントへも、コードを変えずに接続先を切り替えられる。
    """
    # API キーが無い場合は LLM を使わない合図として None を返す
    if not config.use_llm:
        return None
    # openai パッケージは遅延 import（ルールベース運用時は不要なため）
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise LLMError(
            "openai パッケージが見つかりません。`pip install -r requirements.txt` を実行してください。"
        ) from exc
    kwargs = {"api_key": config.api_key}
    # base_url を渡したときだけ互換エンドポイントへ接続する
    if config.base_url:
        kwargs["base_url"] = config.base_url
    return OpenAI(**kwargs)


# 実行中に指定したモデル名 → 応答に入っていた実際のモデルの識別子（どのモデルで得た結果かの記録用）
_RESPONSE_MODELS: Dict[str, List[str]] = {}


def response_models() -> Dict[str, List[str]]:
    """この実行で LLM を呼んだときの、指定したモデル名と実際のモデルの識別子の対応を返す。"""
    return {k: list(v) for k, v in _RESPONSE_MODELS.items()}


@dataclass
class ChatResult:
    """1 往復のチャット補完の結果。本文のほか，出力が途中で切れたかを確かめるための情報を持つ。"""

    content: str
    finish_reason: Optional[str] = None
    model: Optional[str] = None
    usage: Optional[Dict[str, Any]] = None


def chat(client, config: AppConfig, system: str, user: str,
         force_json: bool = False) -> str:
    """1 往復のチャット補完を行い、本文テキストを返す。

    force_json=True のときは response_format で JSON 出力を強制するが、
    互換 API がこのパラメータに未対応の場合は例外になる。その場合は
    response_format を外して自動的に再試行する（互換性の確保）。
    """
    return chat_with_meta(client, config, system, user, force_json).content


def chat_with_meta(client, config: AppConfig, system: str, user: str,
                   force_json: bool = False) -> ChatResult:
    """chat() と同じ呼び出しを行い、本文に加えて finish_reason・応答のモデル・usage を返す。"""
    if client is None:
        raise LLMError("LLM クライアントが None です（API キー未設定）。")

    create_kwargs = {
        "model": config.model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    # temperature が None のときは送らない（既定値以外を受け付けないモデルがあるため）
    if config.temperature is not None:
        create_kwargs["temperature"] = config.temperature
    if force_json:
        # 対応モデルのみ有効。互換 API が未対応なら例外になるため握りつぶして再試行。
        create_kwargs["response_format"] = {"type": "json_object"}

    try:
        resp = client.chat.completions.create(**create_kwargs)
    except Exception as exc:  # noqa: BLE001
        if not force_json:
            raise LLMError(_describe_call_error(exc, config)) from exc
        # response_format 非対応の可能性 → 外して再試行
        create_kwargs.pop("response_format", None)
        try:
            resp = client.chat.completions.create(**create_kwargs)
        except Exception as exc2:  # noqa: BLE001
            raise LLMError(_describe_call_error(exc2, config)) from exc2

    # content が None で返るモデルもあるため空文字に正規化する
    choice = resp.choices[0]
    usage = getattr(resp, "usage", None)
    response_model = getattr(resp, "model", None)
    if response_model:
        seen = _RESPONSE_MODELS.setdefault(config.model, [])
        if response_model not in seen:
            seen.append(response_model)
    return ChatResult(
        content=choice.message.content or "",
        finish_reason=getattr(choice, "finish_reason", None),
        model=response_model,
        usage=usage.model_dump() if hasattr(usage, "model_dump") else None,
    )


def _describe_call_error(exc: Exception, config: AppConfig) -> str:
    """LLM 呼び出しの失敗理由を、対処が分かる形のメッセージにする。"""
    msg = f"LLM 呼び出しに失敗しました（model={config.model}）: {exc}"
    if "temperature" in str(exc):
        msg += ("\n  → このモデルは既定値以外の temperature を受け付けない可能性があります。"
                ".env の LLM_TEMPERATURE（工程別なら KEYWORD_TEMPERATURE・DECOMPOSITION_TEMPERATURE・"
                "FILTER_TEMPERATURE）を default にするか、未設定にしてください。")
    return msg


# --------------------------------------------------------------------------- #
# JSON 抽出
# --------------------------------------------------------------------------- #
_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)


def _strip_fences(text: str) -> str:
    """LLM 出力から Markdown のコードフェンス（```json ... ```）を取り除く。

    「JSON のみ出力せよ」と指示しても ``` で囲んで返すモデルがあるため、
    フェンス内の中身だけを取り出す。フェンスが無ければ元のテキストを返す。
    """
    m = _FENCE_RE.search(text)
    if m:
        return m.group(1).strip()
    return text.strip()


def _extract_outermost(text: str, open_ch: str, close_ch: str) -> Optional[str]:
    """最初の open_ch から対応する close_ch までを抽出する。

    アルゴリズム: 括弧の深さを数えながら 1 文字ずつ走査し、深さが 0 に戻った
    位置を「最初の括弧に対応する閉じ括弧」とみなす。これにより、前後に説明文が
    付いていても JSON 本体だけを切り出せる（ネストした括弧にも対応）。
    """
    start = text.find(open_ch)
    if start == -1:
        return None
    depth = 0
    for i in range(start, len(text)):
        c = text[i]
        if c == open_ch:
            depth += 1
        elif c == close_ch:
            depth -= 1
            # 深さが 0 に戻った時点が、最初の括弧に対応する閉じ括弧
            if depth == 0:
                return text[start : i + 1]
    return None


def parse_json(text: str, object_pairs_hook: Optional[Callable[[List[Any]], Any]] = None) -> Any:
    """LLM 出力テキストから JSON をできる限り頑健に取り出してパースする。

    アルゴリズム（3 段階で緩やかに救済する）:
        1. フェンス除去後の全文をそのまま json.loads する
        2. 失敗したら最外のオブジェクト {...} を切り出して再試行する
        3. それも失敗したら最外の配列 [...] を切り出して再試行する
    いずれも失敗した場合のみ LLMError を送出する（呼び出し側が再試行できる）。
    object_pairs_hook は json.loads にそのまま渡す（重複したキーを見つけたい場合など）。
    """
    cleaned = _strip_fences(text)
    # 1) そのまま
    try:
        return json.loads(cleaned, object_pairs_hook=object_pairs_hook)
    except json.JSONDecodeError:
        pass
    # 2) 最外のオブジェクト {...}
    obj = _extract_outermost(cleaned, "{", "}")
    if obj:
        try:
            return json.loads(obj, object_pairs_hook=object_pairs_hook)
        except json.JSONDecodeError:
            pass
    # 3) 最外の配列 [...]
    arr = _extract_outermost(cleaned, "[", "]")
    if arr:
        try:
            return json.loads(arr, object_pairs_hook=object_pairs_hook)
        except json.JSONDecodeError:
            pass
    raise LLMError("LLM 出力から有効な JSON を抽出できませんでした。")


# JSON として読めなかったときに user プロンプトへ足す文
JSON_RETRY_NOTE = (
    "\n\n# 重要\n直前の出力は有効な JSON として解析できませんでした。"
    "前置き・後置き・コードフェンス・説明文を一切付けず、"
    "指定スキーマに厳密一致する JSON オブジェクトのみを出力してください。"
)


def chat_json(client, config: AppConfig, system: str, user: str) -> Any:
    """JSON を期待するチャット。失敗時は再試行する。

    アルゴリズム: chat() → parse_json() を最大 (max_json_retries + 1) 回試す。
    失敗するたびに user プロンプトへ「JSON のみを返せ」という追記を足して
    指示を強め、同じ失敗を繰り返しにくくする。全て失敗したら LLMError。
    """
    last_err: Optional[Exception] = None
    attempts = max(1, config.max_json_retries + 1)
    cur_user = user
    for attempt in range(attempts):
        try:
            text = chat(client, config, system, cur_user, force_json=True)
            return parse_json(text)
        except LLMError as exc:
            last_err = exc
            # 再試行時は「JSON のみで返す」よう強く促す
            cur_user = user + JSON_RETRY_NOTE
    raise LLMError(f"JSON 生成に {attempts} 回失敗しました: {last_err}")
