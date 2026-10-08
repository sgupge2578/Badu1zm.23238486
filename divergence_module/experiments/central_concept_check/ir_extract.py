"""
ir_extract.py
=============
実験1の1: IR_1215 の中で「納得感」とその言い換え、関連表現がどの項目に、
どんな文脈で書かれているかを抜き出す。

判定には central_concepts.json の SP-003 の pattern（言い換え）と
_ir_extraction.related_pattern（関連表現）を使う。

実行（divergence_module/ から）:
    python experiments/central_concept_check/ir_extract.py
出力: ir_context.md
"""

from __future__ import annotations

import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))

from ir_loader import load_ir_records, select_ir_record  # noqa: E402


def walk(obj, path=""):
    """dict / list を再帰的にたどり、(項目のパス, 文字列) を返す。"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from walk(v, f"{path}.{k}" if path else k)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from walk(v, f"{path}[{i}]")
    elif isinstance(obj, str):
        yield path, obj


def main() -> None:
    with open(os.path.join(HERE, "central_concepts.json"), encoding="utf-8") as f:
        concepts = json.load(f)
    core = re.compile(concepts["SP-003"]["pattern"], re.IGNORECASE)
    related = re.compile(concepts["_ir_extraction"]["related_pattern"], re.IGNORECASE)

    ir = select_ir_record(load_ir_records(os.path.join(ROOT, "data", "IR_1215.jsonl")))
    lines = ["# IR_1215 の中の「納得感」とその近い表現", "",
             f"- session_id: {ir.session_id} / stage: {ir.stage}",
             "- 判定: central_concepts.json の SP-003 の pattern（言い換え）と related_pattern（関連表現）",
             "", "| 項目 | 一致した語 | 区分 | 記述（全文） |", "|---|---|---|---|"]
    n_core = 0
    for path, text in walk(ir.raw.get("objective_card", {}), "objective_card"):
        hits_core = sorted(set(m.group(0) for m in core.finditer(text)))
        hits_rel = sorted(set(m.group(0) for m in related.finditer(text)))
        if not hits_core and not hits_rel:
            continue
        kind = "言い換え" if hits_core else "関連表現のみ"
        n_core += bool(hits_core)
        lines.append(f"| `{path}` | {', '.join(hits_core + hits_rel)} | {kind} | {text} |")
    lines += ["", f"言い換えに当たる記述: {n_core} 件"]
    text = "\n".join(lines)
    with open(os.path.join(HERE, "ir_context.md"), "w", encoding="utf-8") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()
