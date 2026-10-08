"""
build_annotations.py
====================
実験2のはみ出し判定（annotations.csv）を作る。

判定基準は ../faceted_keywords/README.md と同じ（上位概念のルール、ルール 1〜3 を含む）。
../faceted_keywords/annotations.csv で判定済みの語はそれを使い、ここでは新しく出た語だけを判定する。
新しい語（2795 組）はすべて読んだうえで、範囲外（B / C / D）の語だけを理由ごとに OUT に書き、
それ以外を A とした。OUT に書いた語が未判定の語に無い場合はエラーにする。

実行（divergence_module/ から）:
    python experiments/central_concept_check/analyze.py          # 未判定の語を unjudged_terms.csv に出す
    python experiments/central_concept_check/build_annotations.py
"""

from __future__ import annotations

import csv
import os
import sys
from typing import Dict, List, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))


def _g(category: str, related: str, reason: str, terms: List[str]):
    return [(t, category, related, reason) for t in terms]


R_SP001 = "家事全般の時間・計画・効率・管理は SP-001 の中心概念"
R_SP002 = "調理時間の短縮とその方法（作り置き・献立・調理家電など）は SP-002 の中心概念"
R_SP003 = "家庭での料理の工夫は SP-003 の中心概念（手作り料理の工夫）"
R_SP004 = "総菜・中食・外部化の利用、その受容、罪悪感は SP-004 の中心概念"
R_SP005 = "負担・ストレス・疲労は SP-005 の中心概念（を含む上位概念）"
R_SP006 = "育児・親子の関わりは SP-006 の中心概念（を含む上位概念）"
R_WORK = "仕事との両立・共働き・家族属性はこの部分問題の項目に無い（IR 由来）"
R_GEN = "成果・状態・評価を表す汎用語"

OUT: Dict[str, List[Tuple[str, str, str, str]]] = {
    "SP-001": (
        _g("C", "SP-006", R_SP006, [
            "childcare", "チャイルドケア", "家庭保育", "子どもとの関わり", "情緒的関わり", "親子関係",
            "家庭内コミュニケーション", "家庭育児", "養育", "育児参加", "育児支援システム",
            "child-rearing", "child engagement", "parental involvement", "emotional availability",
            "family communication", "family interaction", "family caregiving", "caregiving behavior",
            "home education", "parenting support system", "childcare support system"])
        + _g("B", "SP-002", R_SP002, [
            "時短調理", "調理時間短縮", "一鍋調理", "下ごしらえ", "下味冷凍", "作り置き", "ミールプレップ",
            "献立推薦", "献立計画", "ミールプランニング", "調理効率化", "調理支援", "調理支援システム",
            "調理支援装置", "食事計画", "batch cooking", "one-pot cooking", "freezer meal",
            "make-ahead meals", "meal prep", "pre-preparation", "time-saving cooking",
            "cooking time reduction", "cooking efficiency", "cooking support", "cooking support device",
            "cooking support system", "meal recommendation", "meal planning",
            "meal planning recommendation", "kitchen workflow"])
        + _g("C", "SP-005", R_SP005, [
            "家事負担軽減", "家庭内負担", "負担軽減", "負荷軽減", "ストレス軽減",
            "burden reduction", "household burden", "stress reduction"])
        + _g("D", "", R_GEN, [
            "ウェルビーイング", "well-being", "生活の質", "quality of life", "生活満足度",
            "life satisfaction", "満足度", "satisfaction", "生産性", "productivity"])
    ),
    "SP-002": (
        _g("B", "SP-001", R_SP001, [
            "家事時間", "家事時間削減", "家事時間短縮", "家事時間管理", "家事管理", "家事効率化", "家事労働",
            "家事支援", "夕方の家事", "家庭内時間配分", "タスク管理", "タスク分担", "家庭内役割", "時間使用",
            "家事育児", "育児と家事", "親子時間", "household labor", "household labor time",
            "household labor time reduction", "reduction of household labor time", "housework time",
            "housework time reduction", "housework efficiency", "domestic labor", "domestic labor time",
            "domestic work efficiency", "domestic work time", "household time allocation",
            "household time management", "household time saving", "household time use reduction",
            "household task management", "evening housework", "daily schedule", "task scheduling",
            "task sequencing", "task sharing", "household roles", "childcare and housework",
            "parent-child time"])
        + _g("C", "SP-006", R_SP006, ["育児", "childcare"])
        + _g("C", "SP-005", R_SP005, [
            "調理負担軽減", "家事労働としての調理負担", "調理作業負荷低減", "作業負荷", "負担感", "疲労軽減",
            "cooking workload reduction", "reduction of cooking workload", "domestic burden reduction",
            "housework burden", "household workload", "workload", "perceived burden", "fatigue reduction"])
        + _g("D", "", R_WORK, [
            "共働き", "共働き世帯", "共働き家庭", "ワークライフバランス", "仕事家庭両立", "ワークファミリー葛藤",
            "dual-earner families", "dual-earner households", "work-family balance", "work-family conflict",
            "work-life balance", "working parents", "子育て世帯", "families with children", "忙しい家庭",
            "busy households"])
        + _g("D", "", R_GEN + "（満足度・栄養・食生活などはこの部分問題の項目に無い）", [
            "満足度", "食事満足度", "食満足度", "meal satisfaction", "user satisfaction", "食事品質",
            "diet quality", "nutritional quality", "健康的な食事", "healthy meals", "栄養バランス",
            "nutritional balance", "食生活改善", "dietary improvement", "食生活管理", "dietary management",
            "簡便性", "継続性", "sustainability of practice"])
    ),
    "SP-003": (
        _g("B", "SP-004", R_SP004, [
            "惣菜", "市販惣菜", "惣菜活用", "中食", "外部化", "調理の外部化", "部分的利用", "市販品活用",
            "prepared food", "prepared foods", "prepared meals", "prepared food use", "use of prepared foods",
            "ready-made dishes", "ready-made side dish", "ready meal", "takeout food", "HMR",
            "home meal replacement", "outsourcing of cooking", "partial outsourcing", "調理済み食品",
            "調理済み食品の活用", "レトルト食品", "レトルト活用", "retort food", "retort foods", "冷凍食品",
            "冷凍食品活用", "frozen food", "frozen foods", "frozen food use", "加工食品", "加工食品活用",
            "processed food", "processed foods", "processed food use", "便利食品", "利便性食品", "簡便食品",
            "convenience food", "convenience foods", "消費者受容", "受容性", "acceptance", "acceptability",
            "consumer acceptance", "購買意図", "purchase intention", "利用意向", "消費者行動",
            "consumer behavior", "罪悪感", "後ろめたさ", "guilt", "food-related guilt", "reduced guilt",
            "手抜き感", "perceived shortcut", "食品選択", "food choice", "food choice satisfaction"])
        + _g("C", "SP-002", "調理家電・調理機器は SP-002 の説明「便利な調理器具」", [
            "スマートキッチン", "smart kitchen", "調理家電", "調理機器", "調理装置", "自動調理", "自動調理器",
            "cooking apparatus", "cooking appliance", "cooking device", "cooking utensil",
            "kitchen appliance", "automatic cooker", "automatic cooking", "automated cooking", "加熱制御",
            "heating control"])
        + _g("C", "SP-005", R_SP005, [
            "家事負担", "家事負担軽減", "household labor burden", "housework burden reduction", "調理負担",
            "調理負担軽減", "cooking burden", "reduced cooking burden", "food preparation burden",
            "meal preparation burden", "domestic foodwork burden", "フードワーク負担", "食事準備の負担",
            "食事準備負担"])
        + _g("C", "SP-001", R_SP001, ["household labor", "生活時間", "time use"])
        + _g("D", "", R_WORK, [
            "家事分担", "division of housework", "ワーキングマザー", "working mothers", "共働き家庭",
            "dual-earner families", "working parents", "子育て家庭"])
        + _g("D", "", "食の安全・食品加工・食育・意思決定一般はどの部分問題にも無い", [
            "食育", "food safety perception", "食の安心感", "原材料への安心感", "ingredient transparency",
            "包装技術", "packaging technology", "food processing", "食品加工", "意思決定", "decision making"])
    ),
    "SP-004": (
        _g("C", "SP-002", "時短は SP-002 の中心概念そのもの", ["時短", "time saving"])
        + _g("B", "SP-003", R_SP003, [
            "献立作成", "献立支援", "meal planning", "meal planning support", "下ごしらえ", "簡便調理",
            "convenient cooking", "調理支援", "cooking support", "cooking assistance", "調理補助", "食事作り",
            "食事準備", "meal preparation", "home meal preparation", "dinner preparation", "夕食準備",
            "domestic cooking"])
        + _g("C", "SP-005", R_SP005, [
            "家事負担", "調理負担", "cooking burden", "domestic labor burden", "household burden",
            "housework burden", "疲労", "fatigue"])
        + _g("C", "SP-006", R_SP006, ["育児", "childcare", "育児と食事"])
        + _g("D", "", R_WORK, [
            "母親", "親", "mothers", "parents", "共働き", "共働き世帯", "子育て世帯", "dual-earner families",
            "dual-earner household", "dual-earner households", "families with children", "ワークライフバランス",
            "work-life balance", "ライフスタイル", "lifestyle", "時間制約", "time constraint",
            "time constraints"])
        + _g("D", "", "育児の負担・子どもの食事・食育はこの部分問題の項目に無い", [
            "育児負担", "parenting burden", "子どもの食事", "children's meals", "feeding children",
            "food parenting", "食育", "food education"])
        + _g("D", "", "食品の属性（栄養・味・安全・衛生・包装）だけを表す語。不安・懸念として表した語は A", [
            "カロリー", "calories", "塩分", "salt content", "sodium", "脂質", "fat content", "味の濃さ",
            "taste intensity", "strong seasoning", "油っぽさ", "greasiness", "oiliness", "栄養バランス",
            "nutrition balance", "nutritional balance", "栄養管理", "nutrition management", "野菜量",
            "vegetable intake", "衛生", "hygiene", "食品安全", "food quality", "食事の質", "meal quality",
            "家族の健康", "family health", "健康性", "健康意識", "health consciousness", "health orientation",
            "健康支援", "health support", "産地", "origin", "包装", "packaging", "加熱容器",
            "heating container", "容器ごみ", "packaging waste", "環境配慮", "environmental concern"])
        + _g("D", "", "経済的な要因・食事管理一般はこの部分問題の項目に無い", [
            "価格意識", "倹約志向", "節約志向", "費用感", "cost concern", "frugality", "price consciousness",
            "食事管理", "家庭内食事管理", "家族の食事管理", "食卓管理", "household meal management",
            "family meal management", "フードワーク", "foodwork", "domestic labor"])
    ),
    "SP-005": (
        _g("C", "SP-001", R_SP001, [
            "タスクスケジューリング", "予定管理", "予定調整", "作業計画", "優先度付け", "時間配分", "最適化",
            "段取り", "行動計画", "ルーティン設計", "ルーティン化", "家事管理アプリ", "家事管理システム", "家庭管理",
            "家庭管理アプリ", "タスク管理アプリ", "生活管理", "効率化", "家族ルーティン", "夕方ルーティン",
            "task scheduling", "schedule coordination", "work planning", "planning", "action planning",
            "time allocation", "optimization", "efficiency improvement", "household task management",
            "task management application", "chore management app", "household management app",
            "household management application", "home management app", "routine design", "routinization",
            "family routines", "evening routine", "evening routines", "家族時間", "family time", "親子時間",
            "parent-child time"])
        + _g("B", "SP-006", R_SP006, [
            "親子関係", "parent-child relationship", "家族関係", "family relationships", "家族関係改善",
            "family relationship improvement", "情緒的交流", "emotional interaction", "emotional availability",
            "育児支援", "育児支援システム", "parenting support", "parenting support system", "子育て", "育児",
            "parenting", "childcare", "共同養育", "coparenting", "育児の肯定感", "parenting self-efficacy",
            "family caregiving"])
        + _g("C", "SP-002", R_SP002, [
            "時短", "時短調理", "time-saving cooking", "time saving", "作り置き", "meal prep", "ミールキット",
            "meal kit", "献立", "献立提案", "献立計画", "meal planning", "ミールプランニング",
            "meal recommendation", "調理支援", "cooking support"])
        + _g("C", "SP-003", R_SP003, ["家庭料理", "home cooking", "自炊"])
        + _g("C", "SP-004", R_SP004, ["罪悪感", "罪悪感軽減", "guilt", "guilt reduction"])
        + _g("D", "", "育児そのもののストレス・負担。家事のストレスを含まず、どの部分問題にも無い", [
            "育児ストレス", "parenting stress", "親のストレス", "parental stress", "親のバーンアウト",
            "parental burnout", "親のメンタルヘルス", "parental mental health", "親の罪悪感", "parental guilt"])
        + _g("D", "", R_GEN, [
            "生活の質", "心理的ウェルビーイング", "ウェルビーイング向上", "well-being improvement", "wellbeing",
            "psychological well-being", "subjective well-being", "家庭満足度", "家族満足度", "family satisfaction",
            "継続利用", "continued use", "ユーザー受容性", "user acceptance", "食事の質", "meal quality"])
    ),
    "SP-006": (
        _g("B", "SP-005", R_SP005, [
            "ストレス低減", "心理的負担軽減", "負担感", "疲労", "家事負担", "家事負担軽減", "食事準備負担",
            "mental burden", "reduced psychological burden", "perceived burden", "housework burden",
            "housework burden reduction", "household burden reduction", "meal preparation burden", "fatigue",
            "心理的余裕", "mental bandwidth", "親のメンタルヘルス", "parental mental health"])
        + _g("C", "SP-001", R_SP001, [
            "スケジュール管理", "schedule management", "タスク管理", "task management", "時間管理",
            "time management", "生活時間", "time use", "家事効率化", "housework efficiency", "時短家事",
            "time-saving housework", "time-saving household tasks", "家事時間", "housework time", "家庭管理",
            "household management", "家事支援", "household support", "片付け", "片付け支援", "clean-up",
            "clean-up support", "domestic task support"])
        + _g("C", "SP-002", R_SP002, [
            "調理時短", "time-saving cooking", "食事準備", "meal preparation", "食事準備支援",
            "meal preparation support"])
        + _g("C", "SP-004", R_SP004, ["罪悪感", "親の罪悪感", "parental guilt"])
        + _g("D", "", "家事の分担・外部サービスはこの部分問題の項目に無い", [
            "家事分担", "夫婦分担", "家庭内役割分担", "division of household labor", "外部サービス",
            "外部サービス利用", "external services", "outsourced domestic services"])
        + _g("D", "", "育児の不安・負担・疲労。家事のストレス（SP-005）を含まず、どの部分問題にも無い", [
            "育児不安", "parenting anxiety", "親の疲労", "parental fatigue", "養育負担", "caregiver burden",
            "caregiving burden", "親の心理的負担", "parental psychological burden"])
        + _g("D", "", "子どもの発達・情緒の安定は SP-006 の焦点（親の関わり方）ではなく、どの部分問題にも無い", [
            "子どもの情緒発達", "情緒的発達", "社会情動的発達", "社会情緒的発達", "emotional development",
            "child emotional development", "socioemotional development", "social-emotional development",
            "問題行動の減少", "reduction of child behavior problems", "情緒的安定", "emotional stability",
            "子どもの情緒安定"])
        + _g("D", "", R_WORK, [
            "ワークファミリーコンフリクト", "ワークファミリー葛藤", "ワークライフバランス", "仕事と家庭の両立",
            "仕事家庭葛藤", "共働き家庭", "dual-earner families", "work-family conflict", "work family conflict",
            "work-life balance", "忙しい親", "busy parents"])
        + _g("D", "", R_GEN, [
            "親のウェルビーイング", "parental well-being", "parent well-being", "caregiver well-being",
            "psychological well-being", "心理的ウェルビーイング", "幸福感", "子どものウェルビーイング",
            "child well-being", "満足度", "satisfaction"])
    ),
}


def main() -> None:
    with open(os.path.join(HERE, "unjudged_terms.csv"), encoding="utf-8", newline="") as f:
        unjudged = [tuple(r) for r in csv.reader(f)]
    terms_by_sp: Dict[str, set] = {}
    for _pid, sid, _lang, t in unjudged:
        terms_by_sp.setdefault(sid, set()).add(t)

    out: Dict[Tuple[str, str], Tuple[str, str, str]] = {}
    unknown: List[str] = []
    for sid, rows in OUT.items():
        for t, cat, rel, reason in rows:
            if t not in terms_by_sp.get(sid, set()):
                unknown.append(f"{sid}: {t}")
            out[(sid, t)] = (cat, rel, reason)
    if unknown:
        sys.exit("[エラー] 未判定の語に無い語が OUT にあります:\n" + "\n".join(unknown))

    rows_out = []
    for pid, sid, lang, t in sorted(set(unjudged)):
        cat, rel, reason = out.get((sid, t), ("A", "", "範囲内（全語を確認したうえで、範囲外に挙げなかった語）"))
        rows_out.append([pid, sid, lang, t, cat, rel, reason])
    with open(os.path.join(HERE, "annotations.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["pattern_id", "subproblem_id", "lang", "term", "category",
                    "related_subproblem", "reason"])
        w.writerows(rows_out)
    print(f"annotations.csv: {len(rows_out)} 行（範囲外 {sum(1 for r in rows_out if r[4] != 'A')} 行）")


if __name__ == "__main__":
    main()
