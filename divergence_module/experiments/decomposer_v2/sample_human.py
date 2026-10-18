"""
sample_human.py
===============
人による確認用の項目を，層別に無作為に選ぶ（PLAN.md 3.1 と「実行前の修正」の修正5）。
divergence_module/ から実行する:

    .venv/bin/python experiments/decomposer_v2/sample_human.py

- J1・J2・J4：各 10 件（各版 5 件。版の中で，項目の多い層に 3 件，もう一方に 2 件）
- J3：30 組（版 × 代表判定の 6 層，各層 5 組）
- 層の件数が足りなければ，同じ版の他の層から，それでも足りなければもう一方の版から補う
- 判定保留の項目は別枠ですべて含める。第2版の統合課題の J4（参考）は含めない
- 乱数シード 20261019。処理の順は J1 → J2 → J3 → J4，版 v1 → v2，ラベルの順

出力:
  human_check.csv      判定を伏せた確認用ファイル（版と LLM の判定は含めない。順番は無作為）
  human_check_key.csv  check_id ごとの項目・版・層・LLM の代表判定・選ばれ方
"""

import argparse
import csv
import os
import random
import sys
from typing import Any, Dict, List

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import evalcommon as ec  # noqa: E402

# 層の分け方（判定 → 層の名前 → その層に入る代表判定）
STRATA: Dict[str, Dict[str, List[str]]] = {
    "J1": {"condition_only": ["condition_only"], "target": ["target"]},
    "J2": {"both": ["both"], "other": ["one_side", "neither"]},
    "J3": {"almost_same": ["almost_same"], "partial": ["partial"], "different": ["different"]},
    "J4": {"almost_whole": ["almost_whole"], "part": ["part"]},
}
PER_VERSION = 5          # J1・J2・J4 の各版の件数
J3_PER_STRATUM = 5       # J3 の各層の件数
CHOICES: Dict[str, str] = {
    "J1": "target＝達成する対象を含む / condition_only＝条件・様子だけ",
    "J2": "both＝両方で扱う / one_side＝片方だけで扱う / neither＝どちらも扱わない",
    "J3": "almost_same＝ほぼ同じ / partial＝一部重なる / different＝異なる",
    "J4": "almost_whole＝ほぼ同じ（元のIRの言い換え） / part＝一部を扱う",
}


def _stratum_of(judge: str, label: str) -> str:
    for name, labels in STRATA[judge].items():
        if label in labels:
            return name
    raise ValueError(label)


def quotas(judge: str, sizes: Dict[str, int]) -> Dict[str, int]:
    """版の中の層ごとの件数。J3 は各層 5。それ以外は 5 件を 3 と 2 に分け，項目の多い層に 3（同数ならラベルの順で先の層）。"""
    names = list(STRATA[judge])
    if judge == "J3":
        return {n: J3_PER_STRATUM for n in names}
    order = sorted(names, key=lambda n: (-sizes.get(n, 0), names.index(n)))
    return {order[0]: 3, order[1]: 2}


def sample(items: Dict[str, List[Dict[str, Any]]], reps: Dict[str, Dict[str, Any]],
           seed: int = ec.SEED) -> List[Dict[str, Any]]:
    rng = random.Random(seed)
    chosen: List[Dict[str, Any]] = []
    for judge in ec.JUDGES:
        pool = {v: {n: [] for n in STRATA[judge]} for v in ec.VERSIONS}
        holds = []
        for it in items[judge]:
            if not ec.judgeable(it) or it["meta"].get("integration"):
                continue
            r = reps.get(it["item_id"])
            if not r or r["status"] == "missing":
                continue
            if r["status"] == "hold":
                holds.append(it)
                continue
            pool[it["version"]][_stratum_of(judge, r["label"])].append(it)
        picked_ids = set()
        deficit = {v: 0 for v in ec.VERSIONS}
        for v in ec.VERSIONS:
            q = quotas(judge, {n: len(xs) for n, xs in pool[v].items()})
            for n in STRATA[judge]:
                cands = sorted(pool[v][n], key=lambda it: it["item_id"])
                k = min(q.get(n, 0), len(cands))
                for it in rng.sample(cands, k):
                    picked_ids.add(it["item_id"])
                    chosen.append({"item": it, "stratum": f"{v}:{n}", "how": "層から抽出"})
                deficit[v] += q.get(n, 0) - k
        # 足りない分を補う（同じ版の他の層 → もう一方の版）
        for v in ec.VERSIONS:
            for src in [v] + [w for w in ec.VERSIONS if w != v]:
                if deficit[v] <= 0:
                    break
                rest = sorted((it for n in STRATA[judge] for it in pool[src][n]
                               if it["item_id"] not in picked_ids), key=lambda it: it["item_id"])
                k = min(deficit[v], len(rest))
                for it in rng.sample(rest, k):
                    picked_ids.add(it["item_id"])
                    chosen.append({"item": it, "stratum": f"{v}:不足分", "how": f"不足分を {src} から補充"})
                deficit[v] -= k
        for it in sorted(holds, key=lambda it: it["item_id"]):
            chosen.append({"item": it, "stratum": f"{it['version']}:判定保留", "how": "判定保留（別枠）"})
    rng.shuffle(chosen)
    for i, c in enumerate(chosen, start=1):
        c["check_id"] = f"H{i:03d}"
    return chosen


def split_prompt(text: str):
    """判定プロンプトを「判定の対象」と「判定の基準」に分ける（出力スキーマは除く）。"""
    target, rest = text.split("# 判定の基準", 1)
    criteria = rest.split("# 出力JSONスキーマ", 1)[0]
    return target.strip(), ("# 判定の基準" + criteria).strip()


def write_files(chosen, reps, prompts, out_dir: str) -> None:
    with open(os.path.join(out_dir, "human_check.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["check_id", "judge", "question", "input", "choices", "human_label", "human_note"])
        for c in chosen:
            it = c["item"]
            _, user, _ = ec.render(it, prompts, swapped=False)
            target, criteria = split_prompt(user)
            w.writerow([c["check_id"], it["judge"], criteria, target, CHOICES[it["judge"]], "", ""])
    with open(os.path.join(out_dir, "human_check_key.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["check_id", "judge", "item_id", "version", "run", "stratum", "how",
                    "llm_status", "llm_label", "llm_labels_3"])
        for c in chosen:
            it = c["item"]
            r = reps[it["item_id"]]
            w.writerow([c["check_id"], it["judge"], it["item_id"], it["version"], it["run"], c["stratum"],
                        c["how"], r["status"], r.get("label") or "", " / ".join(r["labels"])])


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--runs", default=os.path.join(HERE, "runs"))
    p.add_argument("--judgments", default=os.path.join(HERE, "judgments"))
    p.add_argument("--ir", default=os.path.join(ec.ROOT, "data", "IR_1215.jsonl"))
    p.add_argument("--out", default=HERE)
    args = p.parse_args()
    from ir_loader import load_and_select
    card = load_and_select(args.ir).objective_card
    runs, _ = ec.load_runs(args.runs)
    items = ec.build_items(runs, card)
    reps = ec.representative(items, ec.load_judgments(args.judgments))
    chosen = sample(items, reps)
    write_files(chosen, reps, ec.load_prompts(), args.out)
    counts: Dict[str, int] = {}
    for c in chosen:
        key = f"{c['item']['judge']} {c['how']}"
        counts[key] = counts.get(key, 0) + 1
    print(f"[完了] {len(chosen)} 件を human_check.csv に書きました: {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
