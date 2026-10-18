"""Markdown comparison tables from several ``score-release`` reports (keeps reports regenerable from raw runs)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FORMAT = (("jsonStrict", "JSON"), ("schemaValid", "Schema"), ("lintClean", "Lint"), ("exact", "Exact"),
          ("forbiddenOutput", "Extra text"))
TASK_F1 = {
    "task=usecase": (("actors", "Actor F1"), ("useCases", "Use case F1"), ("useCaseRelationsTyped", "Relation F1")),
    "task=class": (("classes", "Class F1"), ("enums", "Enum F1"), ("attributesTyped", "Attr F1 (name+type)"),
                   ("methods", "Method F1"), ("classRelationsTyped", "Relation F1")),
    "task=edit": (("changes", "Change F1"), ("untouchedKept", "Untouched kept")),
    "task=repair": (("changes", "Fix F1"), ("untouchedKept", "Untouched kept")),
}
SLICES = ("language=en", "language=vi", "slice=seen-domain", "slice=unseen-domain", "slice=test-seed-golden",
          "repair:structural", "repair:semantic")


def _value(group: dict[str, Any], key: str) -> str:
    value = group.get(key)
    if value is None:
        return "–"
    if isinstance(value, dict):
        value = value["f1"]
    return f"{100 * value:.1f}"


def _table(header: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    return "\n".join(lines + ["| " + " | ".join(r) + " |" for r in rows])


def compare(reports: dict[str, Path]) -> str:
    data = {name: json.loads(path.read_text(encoding="utf-8")) for name, path in reports.items()}
    group = lambda rep, g: rep["overall"] if g == "overall" else rep["groups"].get(g, {})  # noqa: E731
    parts = ["### Output format (% of records)\n"]
    for g in ("overall", "task=usecase", "task=class", "task=edit", "task=repair"):
        rows = [[name, str(group(rep, g).get("records", 0))] + [_value(group(rep, g), k) for k, _ in FORMAT]
                for name, rep in data.items()]
        parts.append(f"**{g}**\n\n" + _table(["Model", "n"] + [label for _, label in FORMAT], rows) + "\n")
    parts.append("### Content quality per task (F1 %, micro)\n")
    for g, metrics in TASK_F1.items():
        rows = [[name] + [_value(group(rep, g), k) for k, _ in metrics] for name, rep in data.items()]
        parts.append(f"**{g}**\n\n" + _table(["Model"] + [label for _, label in metrics], rows) + "\n")
    parts.append("### Slices (fine-grained F1 %)\n")
    keys = ("useCases", "classes", "attributesTyped", "methods", "classRelationsTyped", "changes")
    rows = []
    for g in SLICES:
        for name, rep in data.items():
            grp = group(rep, g)
            if grp:
                rows.append([g, name, str(grp["records"]), _value(grp, "lintClean")] + [_value(grp, k) for k in keys])
    parts.append(_table(["Slice", "Model", "n", "Lint"] + list(keys), rows) + "\n")
    rows = [[name, f"{rep['secondsPerRecord']:.1f}" if rep.get("secondsPerRecord") else "–", str(rep["missing"])]
            for name, rep in data.items()]
    parts.append("### Speed (Kaggle T4, batched, greedy)\n\n" + _table(["Model", "s/record", "missing"], rows) + "\n")
    return "\n".join(parts)


__all__ = ["compare"]
