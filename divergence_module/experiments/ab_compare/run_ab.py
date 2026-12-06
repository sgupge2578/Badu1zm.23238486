"""
run_ab.py
=========
案 A と案 B の比較（指導教員の回答 1、2026-12-06）。IR が直接解く段階で完了になった場合に、
    A: 完了とし、文献なしで企画案を作る
    B: 必ず 1 回は検索する（すべての項目について S2 を行い、文献をもとに解き直してから企画案を作る）
の 2 つを、同じ S0・S1 の結果から作って比べる。divergence_module/ から実行する:

    .venv/bin/python experiments/ab_compare/run_ab.py

入力は experiments/direct_solve_check/runs/run<N>/ のうち、照合を直した後に完了になった回（RUNS）。
S1 の最もよい候補は、保存した答えから今のコードで決め直す（direct_solve_check/analyze.py の recheck）。
企画案は idea_generator（解決策を 3d の節として渡す）で作り、企画案ごとに IR の項目で点検する。
出力は runs/run<N>/A/・B/ に書く。すでに ideas.json か failed.json がある条件は飛ばす。
"""

import importlib.util
import json
import os
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor
from dataclasses import fields

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))  # divergence_module/
sys.path.insert(0, os.path.join(ROOT, "src"))

ENV = {"OPENAI_MODEL": "gpt-6-luna", "LLM_TEMPERATURE": "default",
       "KEYWORD_MODEL": "gpt-5.5", "KEYWORD_TEMPERATURE": "default",
       "SOLVE_MODEL": "gpt-6-luna", "SOLVE_TEMPERATURE": "default",
       "INSPECT_MODEL": "gpt-6-luna", "INSPECT_TEMPERATURE": "default",
       "LLM_MAX_JSON_RETRIES": "2"}
os.environ.update(ENV)

_v2 = importlib.util.spec_from_file_location(
    "decomposer_v2_run", os.path.join(ROOT, "experiments", "decomposer_v2", "run.py"))
v2run = importlib.util.module_from_spec(_v2)
_v2.loader.exec_module(v2run)
_an = importlib.util.spec_from_file_location(
    "dsc_analyze", os.path.join(ROOT, "experiments", "direct_solve_check", "analyze.py"))
dsc = importlib.util.module_from_spec(_an)
_an.loader.exec_module(dsc)

from config import load_config  # noqa: E402
from idea_generator import generate_ideas  # noqa: E402
from ir_loader import normalize_objective_card  # noqa: E402
from ir_passthrough import now  # noqa: E402
import llm_client  # noqa: E402
from models import IdeaSeed, Source  # noqa: E402
from search_resolve import run_s2  # noqa: E402
import solution_inspector as si  # noqa: E402

SRC_RUNS = os.path.join(ROOT, "experiments", "direct_solve_check", "runs")
RUNS = [2, 4, 5]
NUM_IDEAS = 5
N_JUDGMENTS = 3
CACHE_DIR = os.path.join(ROOT, "data", "cache")


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _dump(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def ir_after_s0(ir):
    """S1 の記録（direct_solve/…）を divergence_log から除いた IR（S0 の直後の IR）。"""
    out = json.loads(json.dumps(ir))
    out["divergence_log"] = [e for e in out.get("divergence_log", [])
                             if not str(e.get("process", "")).startswith("direct_solve/")]
    return out


def idea_text(idea):
    """企画案を点検に渡す文。項目の ID・linked_ir_items（企画案が自分で書いた対応）は含めない。"""
    lines = [f"{idea['concept_name']}：{idea['concept_summary']}"]
    lines += [f"・{f}" for f in idea.get("main_features", [])]
    for key in ("solved_problem", "handled_contradiction", "provided_value"):
        if idea.get(key):
            lines.append(idea[key])
    return "\n".join(lines)


def inspect_ideas(client, config, items, ideas):
    def one(idea):
        text = idea_text(idea)
        res = si.inspect_solution(client, config, items, text, N_JUDGMENTS, idea["idea_id"])
        res["solution_text"] = text
        return res
    with ThreadPoolExecutor(max_workers=5) as ex:
        return list(ex.map(one, ideas))


def make_ideas(card, client, config, solution, keywords, sources, seeds):
    ideas, mode = generate_ideas(card, keywords, sources, seeds, NUM_IDEAS, client, config,
                                 solution_text=solution)
    return [i.to_dict() for i in ideas], mode


def run_condition(n, cond, client, config):
    out = os.path.join(HERE, "runs", f"run{n}", cond)
    if os.path.exists(os.path.join(out, "ideas.json")) or os.path.exists(os.path.join(out, "failed.json")):
        print(f"skip run{n}/{cond}")
        return
    os.makedirs(out, exist_ok=True)
    src = os.path.join(SRC_RUNS, f"run{n}")
    ir = ir_after_s0(_load(os.path.join(src, "ir_s0.json")))
    res = _load(os.path.join(src, "direct_solve.json"))
    items = res["items"]
    cands, best = dsc.recheck(res)
    s1_text = next(i["solution_text"] for i in res["inspections"] if i["candidate_id"] == best["candidate_id"])
    card = normalize_objective_card(ir["objective_card"])
    started = now()
    record = {"run": n, "condition": cond, "env": ENV, "started_at": started,
              "s1_best_candidate_id": best["candidate_id"], "s1_best_marks": best["marks"],
              "s1_route": best["route"]}
    try:
        if cond == "A":
            solution, keywords, sources, seeds = s1_text, {"ja": [], "en": []}, [], []
            record["solution_from"] = "S1"
        else:
            s2 = run_s2(ir, items, [it["id"] for it in items], client, config, CACHE_DIR, N_JUDGMENTS)
            _dump(os.path.join(out, "s2.json"), s2)
            record.update(n_sources=s2["n_sources"], n_seeds=s2["n_seeds"], s2_resolved=s2["resolved"])
            if s2["resolved"]:
                solution = next(i["solution_text"] for i in s2["inspections"]
                                if i["candidate_id"] == s2["best_candidate_id"])
                record.update(solution_from="S2", s2_best_marks=s2["best_marks"], s2_route=s2["route"])
            else:
                solution = s1_text
                record["solution_from"] = "S1（文献 0 件で解き直さなかった）"
            keywords = {"ja": [t for p in s2["items"] for t in p["keywords"]["ja"]],
                        "en": [t for p in s2["items"] for t in p["keywords"]["en"]]}
            seen, sources = set(), []
            for p in s2["items"]:
                for s in p["sources"]:
                    if s["source_id"] not in seen:
                        seen.add(s["source_id"])
                        sources.append(Source(**s))
            names = {f.name for f in fields(IdeaSeed)}
            seeds = [IdeaSeed(**{k: v for k, v in sd.items() if k in names})
                     for p in s2["items"] for sd in p["seeds"]]
        record["solution_text"] = solution
        ideas, mode = make_ideas(card, client, config, solution, keywords, sources, seeds)
        record.update(generator_mode=mode, n_ideas=len(ideas))
        _dump(os.path.join(out, "ideas.json"), {"record": record, "ideas": ideas})
        inspections = inspect_ideas(client, config.for_inspect(), items, ideas)
        _dump(os.path.join(out, "idea_inspection.json"), inspections)
        record["finished_at"] = now()
        record["idea_marks"] = {r["candidate_id"]: r["marks"] for r in inspections}
        _dump(os.path.join(out, "ideas.json"), {"record": record, "ideas": ideas})
        print(f"run{n}/{cond}: ok mode={mode} ideas={len(ideas)} "
              f"sources={record.get('n_sources', 0)}", flush=True)
    except Exception:  # noqa: BLE001
        record.update(error=traceback.format_exc(), finished_at=now())
        _dump(os.path.join(out, "failed.json"), record)
        print(f"run{n}/{cond}: failed\n{record['error']}", flush=True)
    finally:
        _dump(os.path.join(out, "calls.json"), {"env": ENV, "calls": client.calls})


def main():
    config = load_config()
    for n in RUNS:
        for cond in ("A", "B"):
            client = v2run.RecordingClient(llm_client.build_client(config))
            run_condition(n, cond, client, config)


if __name__ == "__main__":
    main()
