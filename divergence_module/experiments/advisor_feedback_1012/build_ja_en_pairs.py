"""
build_ja_en_pairs.py
====================
日本語と英語の検索語の意味の対応（ja_en_criteria.md の指標2）の判定を保持し，
ja_en_pairs.csv と集計（ja_en_results.md）を書き出す。LLM は呼ばない。

判定は Claude が 1 人で付けたもの。区分は「対応」「ずれ」「なし」。
JUDGED に書いた語以外は「対応」とし，対応先は COUNTERPART に書く。
標本のすべての語がファイルに含まれているかは，実行時に確かめる。

実行（divergence_module/ から）:
    python experiments/advisor_feedback_1012/build_ja_en_pairs.py
"""

import csv
import json
import os
from typing import Dict, List, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(HERE)

# (方式, 単位名, ファイル, 部分問題ID or None, 観点名 or None)
SAMPLE = [
    ("条件B（LLM＋辞書語の補強）", "IR全体", os.path.join(HERE, "condB_llm_keyword_plan.json"), None, None),
    ("条件B（ルールベース、図3）", "IR全体", os.path.join(HERE, "fig3_condB_keyword_plan.json"), None, None),
]
for _p, _sps in (("DP-001", ("SP-001", "SP-002")), ("DP-002", ("SP-003", "SP-004")),
                 ("DP-003", ("SP-005", "SP-006"))):
    for _sp in _sps:
        SAMPLE.append(("旧方式の条件C", _sp,
                       os.path.join(EXP, "keyword_scope_check", "runs", f"{_p}_run1.json"), _sp, None))
for _p, _sp in (("DP-001", "SP-001"), ("DP-002", "SP-003")):
    SAMPLE.append(("新方式（P0、gpt-5.5）", _sp,
                   os.path.join(EXP, "central_concept_check", "runs", "P0", f"{_p}_run1.json"), _sp, "*"))

# 「対応」以外の判定: (単位名, 言語, 語) -> (区分, 関係する語, 理由)
JUDGED: Dict[Tuple[str, str, str], Tuple[str, str, str]] = {
    # 条件B（LLM）: ja は 2〜3 語の組み合わせ，en は一般的な研究語で，粒度がそろっていない
    ("B-LLM", "ja", "共働き 家事負担"): ("ずれ", "dual-income households", "en 側は共働きだけ"),
    ("B-LLM", "ja", "育児 家事時間"): ("ずれ", "time management in parenting", "家事時間に当たる語がない"),
    ("B-LLM", "ja", "夕食 調理 簡便化"): ("ずれ", "nutritional meal preparation", "簡便化に当たる語がない"),
    ("B-LLM", "ja", "ワークライフバランス 食生活"): ("ずれ", "work-life balance", "食生活に当たる語がない"),
    ("B-LLM", "ja", "親子関係 コミュニケーション"): ("ずれ", "family communication", "親子 ↔ 家族"),
    ("B-LLM", "ja", "母親 ストレス"): ("ずれ", "child-rearing stress", "母親 ↔ 育児"),
    ("B-LLM", "ja", "栄養バランス 簡便料理"): ("ずれ", "nutritional meal preparation", "簡便に当たる語がない"),
    ("B-LLM", "ja", "育児支援 時間管理"): ("ずれ", "time management in parenting", "支援に当たる語がない"),
    ("B-LLM", "ja", "食生活"): ("なし", "", "食生活に当たる語がない（辞書語の補強で足された語）"),
    ("B-LLM", "ja", "調理"): ("ずれ", "cooking burden", "en は負担の語（辞書語の補強で足された語）"),
    ("B-LLM", "en", "work-life balance"): ("ずれ", "ワークライフバランス 食生活", "ja 側は食生活との組み合わせ"),
    ("B-LLM", "en", "dual-income households"): ("ずれ", "共働き 家事負担", "ja 側は家事負担との組み合わせ"),
    ("B-LLM", "en", "child-rearing stress"): ("ずれ", "母親 ストレス", "育児 ↔ 母親"),
    ("B-LLM", "en", "nutritional meal preparation"): ("ずれ", "栄養バランス 簡便料理", "簡便料理 ↔ 食事準備"),
    ("B-LLM", "en", "family communication"): ("ずれ", "親子関係 コミュニケーション", "家族 ↔ 親子"),
    ("B-LLM", "en", "time management in parenting"): ("ずれ", "育児支援 時間管理", "支援 ↔ 育児"),
    ("B-LLM", "en", "cooking burden"): ("ずれ", "共働き 家事負担", "調理負担に当たる語がない"),
    ("B-LLM", "en", "psychological well-being in parenting"): ("ずれ", "母親 ストレス", "ウェルビーイング ↔ ストレス"),
    # 条件B（ルールベース）: ja と en を別々の辞書から作っている
    ("B-RULE", "ja", "食生活"): ("ずれ", "nutrition", "食生活 ↔ 栄養"),
    ("B-RULE", "ja", "家庭料理"): ("ずれ", "cooking", "家庭料理 ↔ 調理一般"),
    ("B-RULE", "ja", "家事負担"): ("ずれ", "workload reduction", "負担 ↔ 負担の軽減"),
    ("B-RULE", "ja", "調理負担"): ("ずれ", "cooking", "負担に当たる語がない"),
    ("B-RULE", "ja", "家事分担"): ("ずれ", "household chores", "分担に当たる語がない"),
    ("B-RULE", "ja", "夕食 調理 時間"): ("ずれ", "dinner routine", "調理時間 ↔ 夕食の日課"),
    ("B-RULE", "ja", "調理時間"): ("ずれ", "cooking", "時間に当たる語がない"),
    ("B-RULE", "ja", "食生活 簡便化"): ("なし", "", "簡便化に当たる語がない"),
    ("B-RULE", "en", "nutrition"): ("ずれ", "食生活", "栄養 ↔ 食生活"),
    ("B-RULE", "en", "time management"): ("なし", "", "時間管理に当たる語がない"),
    ("B-RULE", "en", "kitchen cleanup"): ("なし", "", "片付けに当たる語がない"),
    ("B-RULE", "en", "workload reduction"): ("ずれ", "家事負担", "負担の軽減 ↔ 負担"),
    ("B-RULE", "en", "daycare"): ("なし", "", "保育園に当たる語がない"),
    ("B-RULE", "en", "dinner routine"): ("ずれ", "夕食 調理 時間", "夕食の日課 ↔ 調理時間"),
    # 旧方式の条件C（各パターンの run1）
    ("SP-001", "ja", "親子コミュニケーション"): ("ずれ", "parent-child interaction", "コミュニケーション ↔ 相互作用"),
    ("SP-001", "ja", "生活時間"): ("ずれ", "daily routines", "時間の使い方 ↔ 日課"),
    ("SP-001", "en", "parent-child interaction"): ("ずれ", "親子コミュニケーション", "相互作用 ↔ コミュニケーション"),
    ("SP-001", "en", "daily routines"): ("ずれ", "生活時間", "日課 ↔ 時間の使い方"),
    ("SP-002", "ja", "家事時間"): ("なし", "", "家事時間に当たる語がない"),
    ("SP-002", "en", "meal preparation"): ("ずれ", "夕食準備", "食事全般 ↔ 夕食"),
    ("SP-003", "ja", "時短調理"): ("ずれ", "time-saving recipes", "調理 ↔ レシピ"),
    ("SP-003", "ja", "料理の合理化"): ("ずれ", "meal preparation optimization", "合理化 ↔ 最適化"),
    ("SP-003", "en", "time-saving recipes"): ("ずれ", "時短調理", "レシピ ↔ 調理"),
    ("SP-003", "en", "culinary techniques"): ("ずれ", "家庭料理の工夫", "調理技術 ↔ 家庭料理の工夫"),
    ("SP-004", "ja", "総菜利用"): ("ずれ", "takeout consumption", "総菜 ↔ 持ち帰り"),
    ("SP-004", "ja", "心理的要因"): ("ずれ", "decision-making factors", "心理 ↔ 意思決定"),
    ("SP-004", "en", "takeout consumption"): ("ずれ", "総菜利用", "持ち帰り ↔ 総菜"),
    ("SP-004", "en", "decision-making factors"): ("ずれ", "心理的要因", "意思決定 ↔ 心理"),
    ("SP-006", "ja", "親子コミュニケーション"): ("なし", "", "コミュニケーションに当たる語がない"),
    ("SP-006", "ja", "家庭環境"): ("ずれ", "family dynamics", "環境 ↔ 力学・関係"),
    ("SP-006", "en", "family dynamics"): ("ずれ", "家庭環境", "力学・関係 ↔ 環境"),
    ("SP-006", "en", "child development"): ("なし", "", "子どもの発達に当たる語がない"),
    # 新方式（P0、run1）の SP-001
    ("SP-001/時間制約・時間配分", "ja", "段取り"): ("ずれ", "routine planning", "段取り ↔ 日課の計画"),
    ("SP-001/時間制約・時間配分", "en", "routine planning"): ("ずれ", "段取り", "日課の計画 ↔ 段取り"),
    ("SP-001/家事効率化", "ja", "調理"): ("ずれ", "meal preparation", "調理 ↔ 食事の準備"),
    ("SP-001/家事効率化", "en", "meal preparation"): ("ずれ", "調理", "食事の準備 ↔ 調理"),
    ("SP-001/育児・親子時間", "ja", "親子関係"): ("ずれ", "parent-child interaction", "関係 ↔ 相互作用"),
    ("SP-001/育児・親子時間", "en", "parent-child interaction"): ("ずれ", "親子関係", "相互作用 ↔ 関係"),
    ("SP-001/育児・親子時間", "en", "family time"): ("ずれ", "親子時間", "家族 ↔ 親子"),
    # 新方式（P0、run1）の SP-003
    ("SP-003/手作り感・納得感", "ja", "手作り志向"): ("ずれ", "perceived homemade", "志向 ↔ 知覚"),
    ("SP-003/手作り感・納得感", "ja", "納得感"): ("ずれ", "satisfaction", "納得 ↔ 満足"),
    ("SP-003/手作り感・納得感", "en", "from scratch"): ("ずれ", "手作り", "一から作る ↔ 手作り"),
    ("SP-003/手作り感・納得感", "en", "scratch cooking"): ("ずれ", "手作り", "一から作る調理 ↔ 手作り"),
    ("SP-003/時短・効率化", "ja", "効率化"): ("ずれ", "efficient cooking", "効率化一般 ↔ 調理の効率"),
    ("SP-003/時短・効率化", "en", "efficient cooking"): ("ずれ", "効率化", "調理の効率 ↔ 効率化一般"),
    ("SP-003/調理工程の工夫", "ja", "段取り"): ("ずれ", "prep work", "段取り ↔ 下準備"),
    ("SP-003/調理工程の工夫", "ja", "工程短縮"): ("ずれ", "process simplification", "短縮 ↔ 簡素化"),
    ("SP-003/調理工程の工夫", "en", "process simplification"): ("ずれ", "工程短縮", "簡素化 ↔ 短縮"),
    ("SP-003/栄養バランス", "ja", "健康的"): ("ずれ", "healthy diet", "形容詞 ↔ 健康的な食事"),
    ("SP-003/栄養バランス", "en", "healthy diet"): ("ずれ", "健康的", "健康的な食事 ↔ 形容詞"),
    ("SP-003/支援技術・製品", "ja", "調理器具"): ("ずれ", "cooking appliance", "器具 ↔ 家電"),
}


def _units(method: str, unit: str, path: str, sp_id, facet) -> List[Tuple[str, List[str], List[str]]]:
    """標本 1 件から (判定キーの単位名, ja, en) のリストを返す。"""
    with open(path, encoding="utf-8") as f:
        plan = json.load(f)
    if sp_id is None:
        key = "B-RULE" if "ルール" in method else "B-LLM"
        kw = plan["ir_keywords"]
        return [(key, kw["ja"], kw["en"])]
    sp = next(s for s in plan["subproblem_keywords"] if s["subproblem_id"] == sp_id)
    if facet is None:
        return [(sp_id, sp["ja"], sp["en"])]
    return [(f"{sp_id}/{fc['facet']}", fc["ja"], fc["en"]) for fc in sp["facets"]]


def main() -> None:
    rows = []
    used = set()
    for method, unit, path, sp_id, facet in SAMPLE:
        for key, ja, en in _units(method, unit, path, sp_id, facet):
            for lang, terms in (("ja", ja), ("en", en)):
                for t in terms:
                    verdict, other, reason = JUDGED.get((key, lang, t), ("対応", "", ""))
                    if (key, lang, t) in JUDGED:
                        used.add((key, lang, t))
                    rows.append([method, key, lang, t, verdict, other, reason])
    unused = set(JUDGED) - used
    if unused:
        raise SystemExit(f"判定に書いたが標本に無い語があります: {sorted(unused)}")

    with open(os.path.join(HERE, "ja_en_pairs.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["method", "unit", "lang", "term", "verdict", "related_term", "reason"])
        w.writerows(rows)

    # 方式ごとの集計
    lines = ["| 方式 | 語数（ja+en） | 対応 | ずれ | なし |", "|---|---|---|---|---|"]
    methods = []
    for r in rows:
        if r[0] not in methods:
            methods.append(r[0])
    for m in methods:
        rs = [r for r in rows if r[0] == m]
        n = len(rs)
        c = {v: sum(1 for r in rs if r[4] == v) for v in ("対応", "ずれ", "なし")}
        lines.append(f"| {m} | {n} | {c['対応']}（{c['対応'] * 100 // n}%） | "
                     f"{c['ずれ']}（{c['ずれ'] * 100 // n}%） | {c['なし']}（{c['なし'] * 100 // n}%） |")
    with open(os.path.join(HERE, "ja_en_results.md"), "w", encoding="utf-8") as f:
        f.write("# 日本語と英語の検索語の意味の対応（標本、Claude による判定）\n\n")
        f.write("判定基準は `ja_en_criteria.md`、語ごとの判定は `ja_en_pairs.csv`。\n\n")
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
