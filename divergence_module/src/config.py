"""
config.py
=========
.env から API キーや LLM 設定を読み込む。

OpenAI 互換 API を想定しているため、以下を環境変数で受け取る:
    OPENAI_API_KEY   : API キー（必須。無い場合はルールベースにフォールバック）
    OPENAI_BASE_URL  : 互換 API のエンドポイント（省略可。OpenAI 本家なら不要）
    OPENAI_MODEL     : 使用モデル名（省略時 gpt-6-luna。2026-11-23 に gpt-4o-mini から変更）
    LLM_TEMPERATURE  : 生成温度（省略時または "default" なら temperature を送らず API の既定値を使う。
                       gpt-6-luna・gpt-5.5 は既定値以外の温度を受け付けないため）
    KEYWORD_MODEL    : 検索語生成（条件 B・C）だけに使うモデル名（省略時 OPENAI_MODEL）
    KEYWORD_TEMPERATURE : 検索語生成の温度（省略時 LLM_TEMPERATURE）。
                       "default" と書くと temperature を送らず API の既定値を使う
                       （gpt-5 系・o 系など、既定値以外の温度を受け付けないモデル用）
    DECOMPOSITION_MODEL / DECOMPOSITION_TEMPERATURE :
                       問題分割だけに使うモデル名と温度（省略時 OPENAI_MODEL / LLM_TEMPERATURE）。
                       温度の "default" の扱いは KEYWORD_TEMPERATURE と同じ
    FILTER_MODEL / FILTER_TEMPERATURE :
                       問題分割のフィルター（8要件）の LLM 判定だけに使うモデル名と温度
                       （省略時 OPENAI_MODEL / LLM_TEMPERATURE）。温度の "default" の扱いは同じ
    SOLVE_MODEL / SOLVE_TEMPERATURE :
                       IR を直接解く段階（S1。2026-12-06 試行）だけに使うモデル名と温度
                       （省略時 OPENAI_MODEL / LLM_TEMPERATURE）。温度の "default" の扱いは同じ
    INSPECT_MODEL / INSPECT_TEMPERATURE :
                       解決策の点検（確信度。2026-12-06 試行）だけに使うモデル名と温度
                       （省略時 OPENAI_MODEL / LLM_TEMPERATURE）。温度の "default" の扱いは同じ
    LLM_MAX_JSON_RETRIES : JSON として読めなかったときの再試行回数（省略時 2）
    IR_COPY_MAX_RETRIES  : 問題分割の IRW で，出力が入力の IR を一字一句写せていなかったときの
                       再試行回数（省略時 2）。LLM_MAX_JSON_RETRIES とは別に数える

API キーが無くてもパイプライン自体は通せるよう、use_llm フラグで分岐する。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, replace
from typing import Optional, Tuple

# python-dotenv は必須依存にしない。未インストール環境でも import エラーで
# 落ちないように、同名のダミー関数で置き換えてから読み込みを続行する。
try:
    from dotenv import load_dotenv
except ImportError:  # python-dotenv 未インストール時もクラッシュさせない
    def load_dotenv(*_args, **_kwargs):  # type: ignore
        """python-dotenv が無い環境用の代替関数。

        .env を読み込まずに False を返すだけの何もしない関数。
        環境変数が直接設定されていれば、これでも設定読み込みは成立する。
        """
        return False


@dataclass
class AppConfig:
    """LLM 呼び出しと外部 API 利用に必要な設定値をまとめて保持する。

    このオブジェクト 1 つを各エージェント（キーワード生成・問題分割・種抽出・
    企画生成）へ渡すことで、設定の読み込み箇所を 1 か所に集約する。
    """

    api_key: Optional[str] = None
    base_url: Optional[str] = None
    model: str = "gpt-6-luna"
    # None のときは temperature を送らず API の既定値を使う
    temperature: Optional[float] = None
    # 検索語生成だけに使うモデルと温度（None なら model / temperature と同じ）
    keyword_model: Optional[str] = None
    keyword_temperature: Optional[float] = None
    keyword_temperature_is_default: bool = False
    # 問題分割だけに使うモデルと温度（None なら model / temperature と同じ）
    decomposition_model: Optional[str] = None
    decomposition_temperature: Optional[float] = None
    decomposition_temperature_is_default: bool = False
    # フィルター（8要件）の LLM 判定だけに使うモデルと温度（None なら model / temperature と同じ）
    filter_model: Optional[str] = None
    filter_temperature: Optional[float] = None
    filter_temperature_is_default: bool = False
    # IR を直接解く段階（S1）だけに使うモデルと温度（None なら model / temperature と同じ）
    solve_model: Optional[str] = None
    solve_temperature: Optional[float] = None
    solve_temperature_is_default: bool = False
    # 解決策の点検だけに使うモデルと温度（None なら model / temperature と同じ）
    inspect_model: Optional[str] = None
    inspect_temperature: Optional[float] = None
    inspect_temperature_is_default: bool = False
    # JSON 生成失敗時の再試行回数
    max_json_retries: int = 2
    # IRW で，出力が入力の IR を写せていなかったときの再試行回数（JSON の再試行とは別）
    ir_copy_max_retries: int = 2
    # CiNii Research OpenSearch API のアプリケーションID（自動検索モードで必須）
    cinii_app_id: Optional[str] = None

    @property
    def use_llm(self) -> bool:
        """LLM を使える設定になっているかを返す。

        API キーの有無だけを判定条件とし、これが LLM パスとルールベースパスの
        唯一の分岐点になる（--no-llm 指定時は呼び出し側が api_key を None にする）。
        """
        return bool(self.api_key)

    def for_keywords(self) -> "AppConfig":
        """検索語生成用の設定（モデルと温度だけを差し替えた複製）を返す。

        検索語生成は企画案生成などとは別のモデルで試せるようにするため、
        呼び出し側（keyword_generator / subproblem_keyword_generator）で使う。
        """
        temperature = self.temperature
        if self.keyword_temperature_is_default:
            temperature = None
        elif self.keyword_temperature is not None:
            temperature = self.keyword_temperature
        return replace(self, model=self.keyword_model or self.model, temperature=temperature)

    def for_decomposition(self) -> "AppConfig":
        """問題分割用の設定（モデルと温度だけを差し替えた複製）を返す。

        問題分割のモデルを比べられるようにするため、problem_decomposer で使う。
        """
        temperature = self.temperature
        if self.decomposition_temperature_is_default:
            temperature = None
        elif self.decomposition_temperature is not None:
            temperature = self.decomposition_temperature
        return replace(self, model=self.decomposition_model or self.model,
                       temperature=temperature)

    def for_filter(self) -> "AppConfig":
        """問題分割のフィルター（8要件）の LLM 判定用の設定を返す。

        判定のモデルを生成のモデルと別に設定できるようにするため、フィルターの処理で使う。
        """
        temperature = self.temperature
        if self.filter_temperature_is_default:
            temperature = None
        elif self.filter_temperature is not None:
            temperature = self.filter_temperature
        return replace(self, model=self.filter_model or self.model, temperature=temperature)

    def _for_stage(self, model: Optional[str], stage_temperature: Optional[float],
                   is_default: bool) -> "AppConfig":
        """工程別のモデルと温度を差し替えた複製を返す（for_solve・for_inspect の共通部分）。"""
        temperature = self.temperature
        if is_default:
            temperature = None
        elif stage_temperature is not None:
            temperature = stage_temperature
        return replace(self, model=model or self.model, temperature=temperature)

    def for_solve(self) -> "AppConfig":
        """IR を直接解く段階（S1）用の設定を返す。"""
        return self._for_stage(self.solve_model, self.solve_temperature,
                               self.solve_temperature_is_default)

    def for_inspect(self) -> "AppConfig":
        """解決策の点検用の設定を返す。判定のモデルを解く段階と別に設定できるようにするため。"""
        return self._for_stage(self.inspect_model, self.inspect_temperature,
                               self.inspect_temperature_is_default)


def _read_stage_temperature(name: str) -> Tuple[Optional[float], bool]:
    """工程別の温度の環境変数を読む。(温度, API の既定値を使うか) を返す。

    未設定なら (None, False)＝全体の温度を使う。"default" なら (None, True)。
    数値に変換できない値は未設定と同じに扱う。
    """
    raw = (os.getenv(name) or "").strip()
    if raw.lower() == "default":
        return None, True
    if raw:
        try:
            return float(raw), False
        except ValueError:
            return None, False
    return None, False


def load_config() -> AppConfig:
    """.env と環境変数を読み込み、AppConfig を組み立てて返す。

    アルゴリズム:
        1. .env を探索して環境変数へ流し込む（無くても続行）
        2. 文字列項目は空文字を None に正規化し「未設定」と区別できるようにする
        3. 数値項目は不正な文字列が入っていても落ちないよう、
           変換失敗時に既定値へフォールバックする
    """
    load_dotenv()  # カレントや上位の .env を探索

    # 文字列項目: 空文字は None に落として「未設定」と同じ扱いにする
    api_key = os.getenv("OPENAI_API_KEY") or None
    base_url = os.getenv("OPENAI_BASE_URL") or None
    model = os.getenv("OPENAI_MODEL") or "gpt-6-luna"

    # 全体の温度: 未設定・"default"・数値でない値は None（temperature を送らない）
    temperature, _ = _read_stage_temperature("LLM_TEMPERATURE")

    # 数値項目: .env の記述ミス（数値でない値）でも例外を出さず既定値に戻す

    try:
        max_json_retries = int(os.getenv("LLM_MAX_JSON_RETRIES", "2"))
    except ValueError:
        max_json_retries = 2

    try:
        ir_copy_max_retries = int(os.getenv("IR_COPY_MAX_RETRIES") or "2")
    except ValueError:
        ir_copy_max_retries = 2

    # 工程別の温度: 未設定なら全体の温度、"default" なら API の既定値、数値ならその値
    keyword_temperature, keyword_temperature_is_default = _read_stage_temperature(
        "KEYWORD_TEMPERATURE")
    decomposition_temperature, decomposition_temperature_is_default = _read_stage_temperature(
        "DECOMPOSITION_TEMPERATURE")
    filter_temperature, filter_temperature_is_default = _read_stage_temperature(
        "FILTER_TEMPERATURE")
    solve_temperature, solve_temperature_is_default = _read_stage_temperature("SOLVE_TEMPERATURE")
    inspect_temperature, inspect_temperature_is_default = _read_stage_temperature(
        "INSPECT_TEMPERATURE")

    return AppConfig(
        api_key=api_key,
        base_url=base_url,
        model=model,
        temperature=temperature,
        keyword_model=os.getenv("KEYWORD_MODEL") or None,
        keyword_temperature=keyword_temperature,
        keyword_temperature_is_default=keyword_temperature_is_default,
        decomposition_model=os.getenv("DECOMPOSITION_MODEL") or None,
        decomposition_temperature=decomposition_temperature,
        decomposition_temperature_is_default=decomposition_temperature_is_default,
        filter_model=os.getenv("FILTER_MODEL") or None,
        filter_temperature=filter_temperature,
        filter_temperature_is_default=filter_temperature_is_default,
        solve_model=os.getenv("SOLVE_MODEL") or None,
        solve_temperature=solve_temperature,
        solve_temperature_is_default=solve_temperature_is_default,
        inspect_model=os.getenv("INSPECT_MODEL") or None,
        inspect_temperature=inspect_temperature,
        inspect_temperature_is_default=inspect_temperature_is_default,
        max_json_retries=max_json_retries,
        ir_copy_max_retries=ir_copy_max_retries,
        cinii_app_id=os.getenv("CINII_APP_ID") or None,
    )
