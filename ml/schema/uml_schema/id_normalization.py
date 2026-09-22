"""Conservative, deterministic ID repair for *newly generated* diagrams.

This is not an edit/repair canonicalizer: those tasks must preserve existing IDs.
Only relation and constraint ID prefixes are changed. Entity IDs and all domain
content remain untouched, and ordinary schema/lint validation still follows.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from typing import Any, Literal

ID_NORMALIZER_VERSION = "1.0.0"
DiagramType = Literal["usecase", "class"]
_MECHANICAL_ID = re.compile(r"^[A-Za-z][A-Za-z_]*[0-9]+$")


class IdNormalizationError(ValueError):
    """An ID cannot be changed without guessing which element it denotes."""

    def __init__(self, path: str, message: str) -> None:
        super().__init__(message)
        self.path = path


@dataclass(frozen=True)
class IdChange:
    path: str
    before: str
    after: str

    def as_dict(self) -> dict[str, str]:
        return {"path": self.path, "before": self.before, "after": self.after}


@dataclass(frozen=True)
class IdNormalizationResult:
    diagram: dict[str, Any]
    changes: tuple[IdChange, ...]


def _normalize_collection(
    diagram: dict[str, Any],
    collection: str,
    prefix: str,
) -> tuple[list[IdChange], dict[str, str]]:
    items = diagram.get(collection)
    if not isinstance(items, list):
        return [], {}
    valid = re.compile(rf"^{re.escape(prefix)}[0-9]+$")
    ids = [item.get("id") for item in items if isinstance(item, dict)]
    reserved = {value for value in ids if isinstance(value, str) and valid.fullmatch(value)}
    invalid_counts: dict[str, int] = {}
    for value in ids:
        if isinstance(value, str) and not valid.fullmatch(value):
            invalid_counts[value] = invalid_counts.get(value, 0) + 1
    changes: list[IdChange] = []
    mapping: dict[str, str] = {}
    next_number = 1
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        old = item.get("id")
        if not isinstance(old, str) or valid.fullmatch(old) or not _MECHANICAL_ID.fullmatch(old):
            continue  # Unsupported forms remain invalid for the strict schema gate.
        path = f"{collection}[{index}].id"
        if invalid_counts[old] != 1:
            raise IdNormalizationError(path, f"duplicate malformed ID {old!r} is ambiguous")
        while f"{prefix}{next_number}" in reserved:
            next_number += 1
        new = f"{prefix}{next_number}"
        reserved.add(new)
        next_number += 1
        item["id"] = new
        changes.append(IdChange(path, old, new))
        mapping[old] = new
    return changes, mapping


def normalize_generated_ids(diagram_type: DiagramType, diagram: dict[str, Any]) -> IdNormalizationResult:
    """Repair unambiguous relation/constraint prefixes before schema validation.

    Valid IDs are never renumbered. Malformed entity IDs, non-mechanical IDs,
    duplicate malformed IDs and every other schema/lint fault remain failures.
    Apply this to generation output in training and inference/evaluation alike;
    do not apply it to edit/repair output, where ID preservation is part of the task.
    """

    if diagram_type not in {"usecase", "class"}:
        raise ValueError(f"unsupported diagram type: {diagram_type}")
    if not isinstance(diagram, dict):
        raise TypeError("diagram must be an object")
    result = copy.deepcopy(diagram)
    relation_prefix = "r" if diagram_type == "usecase" else "e"
    relation_changes, relation_mapping = _normalize_collection(result, "relations", relation_prefix)
    constraint_changes, _ = _normalize_collection(result, "constraints", "k")
    changes = [*relation_changes, *constraint_changes]

    if relation_mapping and isinstance(result.get("constraints"), list):
        node_collection_names = ("actors", "useCases") if diagram_type == "usecase" else ("classes",)
        node_ids = {
            item.get("id")
            for name in node_collection_names
            for item in (result.get(name) if isinstance(result.get(name), list) else [])
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        }
        for index, constraint in enumerate(result["constraints"]):
            if not isinstance(constraint, dict):
                continue
            target = constraint.get("target")
            if not isinstance(target, str) or target not in relation_mapping:
                continue
            path = f"constraints[{index}].target"
            if target in node_ids:
                raise IdNormalizationError(path, f"target {target!r} matches both a node and a relation")
            updated = relation_mapping[target]
            constraint["target"] = updated
            changes.append(IdChange(path, target, updated))
    return IdNormalizationResult(result, tuple(changes))


__all__ = [
    "ID_NORMALIZER_VERSION",
    "IdChange",
    "IdNormalizationError",
    "IdNormalizationResult",
    "normalize_generated_ids",
]
