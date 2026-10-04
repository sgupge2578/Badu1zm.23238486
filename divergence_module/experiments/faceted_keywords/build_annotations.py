"""
build_annotations.py
====================
観点別の検索語（runs/*/*.json の facets）の判定 annotations.csv を作る。

全 1264 組（部分問題 × 言語 × 語）を 1 行ずつ手で書く代わりに，全語を読んだうえで
範囲外（B / C / D）の語だけを理由ごとにまとめて下の OUT に書き，それ以外を A とする。
OUT に書いた語が実際の出力に無い場合はエラーにする（書き間違いの検出）。

判定基準は README.md の「判定基準」を参照。
実行（divergence_module/ から）:
    python experiments/faceted_keywords/build_annotations.py
"""

from __future__ import annotations

import csv
import glob
import json
import os
import sys
from typing import Dict, List, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))


def _group(category: str, related: str, reason: str, terms: List[str]):
    return [(t, category, related, reason) for t in terms]


# 部分問題ごとの範囲外の語: (語, 区分, 寄っている部分問題, 理由)
OUT: Dict[str, List[Tuple[str, str, str, str]]] = {
    # SP-001 夕方の時間管理の最適化（DP-001）
    "SP-001": (
        _group("C", "SP-006", "育児・親子の関わりは SP-006 の中心概念（を含む上位概念）", [
            "育児支援", "childcare support", "childcare", "parenting", "child rearing",
            "parent-child interaction", "parent-child communication", "child care", "caregiving",
            "育児", "子育て", "保育", "親子相互作用", "親子コミュニケーション", "家庭教育",
            "子どものケア", "養育行動"])
        + _group("C", "SP-005", "家事の負担は SP-005 の中心概念", ["家事負担"])
        + _group("D", "", "育児そのものの効率化はどの部分問題にも無い", [
            "育児の効率化", "parenting efficiency", "childcare efficiency"])
        + _group("D", "", "成果・状態を表す汎用語", ["family life", "家庭生活"])
    ),
    # SP-002 料理にかかる時間の短縮（DP-001）
    "SP-002": (
        _group("B", "SP-001", "時間管理・時間配分・生活時間は SP-001 の中心概念", [
            "time management", "efficient time management", "時間管理", "時間 管理",
            "効率的な時間管理", "scheduling", "スケジューリング", "time use", "生活時間"])
        + _group("C", "SP-005", "家事・調理の負担は SP-005 の中心概念", [
            "housework burden reduction", "meal preparation burden", "cooking burden",
            "household labor burden", "家事負担軽減", "準備負担軽減", "調理負担", "家事負担"])
        + _group("D", "", "評価の汎用語・食生活一般。どの部分問題にも無い", [
            "convenience", "usability", "利便性", "ユーザビリティ", "dietary behavior", "食生活"])
    ),
    # SP-003 手作りの納得感を維持するための工夫（DP-002）
    "SP-003": (
        _group("C", "SP-002", "調理器具は SP-002 の説明「便利な調理器具」", [
            "cooking utensils", "kitchen tools", "cooking devices", "convenient tools",
            "調理器具", "調理道具", "キッチンツール", "便利な道具"])
        + _group("D", "", "食材の品質。どの部分問題にも無い", [
            "fresh ingredients", "seasonal ingredients", "additive-free",
            "新鮮な食材", "季節の食材", "無添加"])
    ),
    # SP-004 外食や総菜利用に対する心理的障壁（DP-002）
    "SP-004": (
        _group("C", "SP-005", "心理的負担は SP-005 の中心概念そのもの", [
            "psychological burden", "心理的負担"])
        + _group("D", "", "食品の品質・健康・安全。どの部分問題の名称・説明・検索意図にも無い", [
            "health-conscious", "health-consciousness", "quality-oriented", "food safety",
            "健康志向", "品質重視", "食の安全", "healthiness", "nutrition", "perceived quality",
            "additives", "cleanliness", "freshness", "ingredients", "quality assurance",
            "healthfulness", "健康感", "栄養", "安全性", "品質知覚", "添加物", "清潔感", "鮮度",
            "原材料", "品質保証"])
        + _group("D", "", "どの部分問題にも無い心理技法", ["food mindfulness", "フードマインドフルネス"])
        + _group("D", "", "成果・状態を表す汎用語", ["well-being", "ウェルビーイング"])
    ),
    # SP-005 家事による心理的ストレスの軽減（DP-003）
    "SP-005": (
        _group("C", "SP-001", "時間管理・計画・家事の効率化は SP-001 の中心概念", [
            "time management", "時間管理", "efficiency of household tasks", "household efficiency",
            "家事の効率化", "家事効率", "household chore planning", "家事の計画",
            "housework management", "家事管理", "household management", "home management",
            "scheduling", "スケジューリング", "prioritization", "優先順位付け",
            "household planning", "chore planning", "家事計画", "task management", "タスク管理",
            "task management system", "タスク管理システム", "planning support", "計画支援"])
        + _group("D", "", "成果・状態を表す汎用語", [
            "management of daily life", "日常生活の管理", "life satisfaction", "well-being",
            "quality of life", "happiness", "生活満足度", "ウェルビーイング", "QOL", "幸福感",
            "主観的幸福感", "leisure time", "余暇時間", "sense of security", "peace of mind",
            "安心感"])
    ),
    # SP-006 子どもとの情緒的な関わりを増やす方法（DP-003）
    "SP-006": (
        _group("B", "SP-005", "心理的負担・ストレス一般は SP-005 の中心概念を含む上位概念", [
            "psychological burden", "stress", "mental health", "emotional burden",
            "心理的負担", "ストレス", "メンタルヘルス", "感情的負担", "mental load", "cognitive load",
            "burden reduction", "stress reduction", "メンタルロード", "精神的負担", "認知的負荷",
            "負担軽減", "ストレス軽減"])
        + _group("C", "SP-001", "スケジューリングは SP-001 の中心概念（時間配分）", [
            "scheduling", "スケジューリング"])
        + _group("D", "", "育児のストレス・負担。家事のストレス（SP-005）を含まず、どの部分問題にも無い", [
            "parenting stress", "parental stress", "caregiving stress", "parenting burden",
            "育児ストレス", "子育てストレス", "親のストレス", "親ストレス", "養育ストレス", "育児負担"])
        + _group("D", "", "就労は SP-006 の制約条件に無い（IR 由来）", ["working parents", "就労家庭"])
        + _group("D", "", "成果・状態を表す汎用語", ["well-being", "ウェルビーイング"])
    ),
}


def main() -> None:
    # 全実行の (pattern_id, subproblem_id, lang, term) を集める（モデル間で共通の判定にする）
    seen: Dict[Tuple[str, str, str], str] = {}
    for path in sorted(glob.glob(os.path.join(HERE, "runs", "*", "*.json"))):
        with open(path, encoding="utf-8") as f:
            plan = json.load(f)
        for k in plan["subproblem_keywords"]:
            for facet in k["facets"]:
                for lang in ("ja", "en"):
                    for t in facet[lang]:
                        seen[(k["subproblem_id"], lang, t)] = k["pattern_id"]

    terms_by_sp: Dict[str, set] = {}
    for (sid, _lang, t) in seen:
        terms_by_sp.setdefault(sid, set()).add(t)

    out: Dict[Tuple[str, str], Tuple[str, str, str]] = {}
    unknown: List[str] = []
    for sid, rows in OUT.items():
        for t, cat, rel, reason in rows:
            if t not in terms_by_sp.get(sid, set()):
                unknown.append(f"{sid}: {t}")
            out[(sid, t)] = (cat, rel, reason)
    if unknown:
        sys.exit("[エラー] 出力に無い語が OUT にあります:\n" + "\n".join(unknown))

    rows_out = []
    for (sid, lang, t), pid in sorted(seen.items()):
        cat, rel, reason = out.get((sid, t), ("A", "", "範囲内（全語を確認したうえで、範囲外に挙げなかった語）"))
        rows_out.append([pid, sid, lang, t, cat, rel, reason])

    with open(os.path.join(HERE, "annotations.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["pattern_id", "subproblem_id", "lang", "term", "category",
                    "related_subproblem", "reason"])
        w.writerows(rows_out)
    print(f"annotations.csv: {len(rows_out)} 行")


if __name__ == "__main__":
    main()
