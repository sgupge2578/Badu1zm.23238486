"""
analyze.py
==========
IRW の 5 回の実行（runs/）を集計し，analysis.json（記録する項目）と results.md（報告する値）を書く。
results.md には PLAN.md の「報告する値」だけを書き，分割の質については判断しない。
LLM は呼ばない。divergence_module/ から実行する:

    .venv/bin/python experiments/decomposer_irw/analyze.py                          # runs/ を集計
    .venv/bin/python experiments/decomposer_irw/analyze.py contradiction_sentences  # そのディレクトリを集計

引数のディレクトリに TITLE.txt があれば，results.md の見出しの後ろに付ける。
"""

import collections
import datetime
import json
import os
import sys
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "src"))

from ir_passthrough import load_json_strict, to_plain  # noqa: E402
from llm_client import LLMError  # noqa: E402

RUNS = os.path.join(HERE, "runs")
CALL_LABELS = {"problem_decomposition/goal_elements": "呼び出し 1（目標の要素）",
               "problem_decomposition/decomposition": "呼び出し 2（問題分割）"}
KINDS = ["changed", "type", "missing", "extra", "duplicate_key", "addition_missing"]


def _load(path: str) -> Optional[Any]:
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _seconds(a: Optional[str], b: Optional[str]) -> Optional[float]:
    if not a or not b:
        return None
    return (datetime.datetime.fromisoformat(b) - datetime.datetime.fromisoformat(a)).total_seconds()


def _parse_raw(raw: Optional[str]) -> Optional[Dict[str, Any]]:
    if not raw:
        return None
    try:
        return to_plain(load_json_strict(raw))
    except LLMError:
        return None


def _outputs_from_ir(ir: Dict[str, Any]) -> Dict[str, Any]:
    """IR から，目標の要素・パターン・部分問題の数を数える。"""
    card = ir.get("objective_card") if isinstance(ir.get("objective_card"), dict) else {}
    elements = card.get("objective_elements")
    out: Dict[str, Any] = {"objective_elements": len(elements) if isinstance(elements, list) else None}
    pd = ir.get("problem_decomposition")
    patterns = pd.get("patterns") if isinstance(pd, dict) else None
    if isinstance(patterns, list):
        out["patterns"] = len(patterns)
        per = []
        for p in patterns:
            sps = p.get("subproblems") if isinstance(p, dict) else None
            sps = sps if isinstance(sps, list) else []
            integ = sum(1 for sp in sps if isinstance(sp, dict) and sp.get("subproblem_type") == "integration")
            per.append({"pattern_id": p.get("pattern_id") if isinstance(p, dict) else None,
                        "regular": len(sps) - integ, "integration": integ})
        out["per_pattern"] = per
    else:
        out["patterns"] = None
    return out


def _validation_values(pd: Dict[str, Any]) -> Dict[str, Any]:
    v = pd.get("validation") or {}
    out: Dict[str, Any] = {}
    if "quotes" in v:
        out["quotes"] = f"{v['quotes']['ok']}/{v['quotes']['total']}"
    for key in ("contradiction_sentences", "overlaps", "quote_sources"):
        if key in v:
            out[key] = f"{v[key]['ok']}/{v[key]['total']}"
    return out


def analyze_run(run_dir: str, trial: Dict[str, Any]) -> Dict[str, Any]:
    check = _load(os.path.join(run_dir, "ir_copy_check.json")) or {"calls": []}
    ir_v2 = _load(os.path.join(run_dir, "ir_decomposed.json"))
    calls_json = _load(os.path.join(run_dir, "calls.json")) or {}
    rec: Dict[str, Any] = {"run": trial.get("run"), "ok": trial.get("ok"), "exit_code": trial.get("exit_code"),
                           "response_models": trial.get("response_models"),
                           "ir_unchanged": trial.get("ir_unchanged"), "calls": []}
    for call in check.get("calls", []):
        attempts = []
        for att in call.get("attempts", []):
            tries = []
            for t in att.get("json_tries", []):
                usage = t.get("usage") or {}
                details = usage.get("completion_tokens_details") or {}
                tries.append({"json_ok": t.get("json_ok"), "finish_reason": t.get("finish_reason"),
                              "response_model": t.get("response_model"),
                              "completion_tokens": usage.get("completion_tokens"),
                              "reasoning_tokens": details.get("reasoning_tokens"),
                              "seconds": _seconds(t.get("started_at"), t.get("finished_at")),
                              "error": t.get("error")})
            attempts.append({"attempt": att.get("attempt"), "copy_ok": att.get("copy_ok"),
                             "mismatches": [{"path": m["path"], "kind": m["kind"]}
                                            for m in att.get("mismatches", [])],
                             "n_mismatches": len(att.get("mismatches", [])),
                             "key_order_changed": [i["path"] for i in att.get("info", [])
                                                   if i.get("kind") == "key_order_changed"],
                             "json_tries": tries})
        last_raw = None
        if call.get("attempts"):
            last_tries = call["attempts"][-1].get("json_tries", [])
            last_raw = last_tries[-1].get("raw") if last_tries else None
        rec["calls"].append({"process": call.get("process"), "ok": call.get("ok"),
                             "n_attempts": len(attempts), "success_attempt": call.get("success_attempt"),
                             "first_attempt_ok": bool(attempts) and bool(attempts[0]["copy_ok"]),
                             "seconds": _seconds(call.get("started_at"), call.get("finished_at")),
                             "attempts": attempts,
                             "last_output": _outputs_from_ir(_parse_raw(last_raw) or {})})
    # 終了の理由
    if rec["ok"]:
        rec["end"] = "成功"
    else:
        failed = [c for c in check.get("calls", []) if not c.get("ok")]
        last_att = failed[-1]["attempts"][-1] if failed and failed[-1].get("attempts") else None
        if last_att is not None and "copy_ok" in last_att:
            rec["end"] = "写しの失敗"
        elif last_att is not None:
            rec["end"] = "JSON として読めなかった"
        else:
            rec["end"] = "そのほか"
    if ir_v2 is not None:
        rec["outputs"] = _outputs_from_ir(ir_v2)
        rec["validation"] = _validation_values(ir_v2.get("problem_decomposition") or {})
    rec["n_api_calls"] = len(calls_json.get("calls", []))
    return rec


def build_results(runs: List[Dict[str, Any]], suffix: str = "") -> str:
    lines: List[str] = []
    a = lines.append
    a("# 結果：問題分割第2版の IRW（案B）の動作確認" + suffix)
    a("")
    a("計画は `PLAN.md`。ここには PLAN.md の「報告する値」だけを書く（分割の質についての判断はしない）。"
      "回ごとの記録は `analysis.json` と `runs/` にある。")
    a("")
    a(f"実行した回数: {len(runs)}（成功 {sum(1 for r in runs if r['ok'])}、"
      f"エラー終了 {sum(1 for r in runs if not r['ok'])}）")
    a("")

    # 1. 写しの成功割合
    a("## 1. 呼び出しごとの写しの成功割合")
    a("")
    a("分母は、その呼び出しを行った回の数。キーの順番の違いは不一致に数えない（件数は下に別に示す）。")
    a("")
    a("| 呼び出し | 行った回数 | 1 回目で成功 | 最終的に成功 | キーの順番の違いがあった試行 |")
    a("|---|---|---|---|---|")
    for process, label in CALL_LABELS.items():
        cs = [c for r in runs for c in r["calls"] if c["process"] == process]
        n = len(cs)
        first = sum(1 for c in cs if c["first_attempt_ok"])
        final = sum(1 for c in cs if c["ok"])
        ko = sum(1 for c in cs for at in c["attempts"] if at["key_order_changed"])
        a(f"| {label} | {n} | {first}/{n} | {final}/{n} | {ko} |")
    a("")
    a("| 回 | 呼び出し 1 の試行（一致した回） | 呼び出し 2 の試行（一致した回） |")
    a("|---|---|---|")
    for r in runs:
        cells = []
        for process in CALL_LABELS:
            c = next((c for c in r["calls"] if c["process"] == process), None)
            cells.append("行っていない" if c is None else
                         f"{c['n_attempts']} 回（{c['success_attempt'] or '一致せず'}）")
        a(f"| run{r['run']} | {cells[0]} | {cells[1]} |")
    a("")

    # 2. 食い違い
    a("## 2. 食い違いの種類別の件数と場所")
    a("")
    counts: Dict[str, int] = collections.Counter()
    where: List[str] = []
    for r in runs:
        for c in r["calls"]:
            for at in c["attempts"]:
                for m in at["mismatches"]:
                    counts[m["kind"]] += 1
                    where.append(f"| run{r['run']} | {CALL_LABELS.get(c['process'], c['process'])} | "
                                 f"{at['attempt']} | {m['kind']} | `{m['path']}` |")
    a("| 種類 | 件数 |")
    a("|---|---|")
    for k in KINDS:
        a(f"| {k} | {counts.get(k, 0)} |")
    a(f"| 合計 | {sum(counts.values())} |")
    a("")
    if where:
        a("| 回 | 呼び出し | 試行 | 種類 | 場所 |")
        a("|---|---|---|---|---|")
        lines.extend(where)
    else:
        a("食い違いはなかった。")
    a("")

    # 3. 失敗して終了した回数
    a("## 3. 写しに失敗して終了した回数")
    a("")
    ends = collections.Counter(r["end"] for r in runs)
    a("| 終了の理由 | 回数 |")
    a("|---|---|")
    for k in ("写しの失敗", "JSON として読めなかった", "そのほか"):
        a(f"| {k} | {ends.get(k, 0)} |")
    a("")

    # 4. 出力されたか
    a("## 4. 目標の要素・パターン・部分問題が出力されたか")
    a("")
    a("成功した回は IR（v2）から、エラー終了した回は最後の試行の出力から数える。")
    a("")
    a("| 回 | 数えたもの | 目標の要素 | パターン | 通常の部分問題（パターンごと） | 統合課題（パターンごと） |")
    a("|---|---|---|---|---|---|")
    for r in runs:
        if r["ok"]:
            src, o = "IR（v2）", r["outputs"]
        else:
            last = {}
            for c in r["calls"]:
                for k, v in c["last_output"].items():
                    if v is not None:
                        last[k] = v
            src, o = "最後の試行の出力", last
        per = o.get("per_pattern") or []
        reg = "・".join(str(p["regular"]) for p in per) or "—"
        integ = "・".join(str(p["integration"]) for p in per) or "—"
        elems = o.get("objective_elements")
        pats = o.get("patterns")
        a(f"| run{r['run']} | {src} | {elems if elems is not None else 'なし'} | "
          f"{pats if pats is not None else 'なし'} | {reg} | {integ} |")
    a("")
    return "\n".join(lines)


def main() -> int:
    global RUNS, HERE
    suffix = ""
    if len(sys.argv) > 1:
        HERE = os.path.join(HERE, sys.argv[1])
        RUNS = os.path.join(HERE, "runs")
        title = os.path.join(HERE, "TITLE.txt")
        if os.path.exists(title):
            with open(title, encoding="utf-8") as f:
                suffix = f.read().strip()
    trials = _load(os.path.join(RUNS, "trials.json")) or []
    runs = [analyze_run(os.path.join(RUNS, f"run{t['run']}"), t) for t in sorted(trials, key=lambda t: t["run"])]
    with open(os.path.join(HERE, "analysis.json"), "w", encoding="utf-8") as f:
        json.dump({"runs": runs}, f, ensure_ascii=False, indent=2)
    with open(os.path.join(HERE, "results.md"), "w", encoding="utf-8") as f:
        f.write(build_results(runs, suffix))
    print(f"[完了] {len(runs)} 回分を集計: analysis.json, results.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
