"""Deterministic fixes applied to a model answer before it is judged. Each one is mechanical — the intended diagram
is not in doubt — and each is recorded on the step, so their effect can be measured. Nothing here changes what the
diagram means: a relation's type, a name, a multiplicity are the model's to repair.
"""

from __future__ import annotations

import copy
import re
from typing import Any

from uml_schema import IdNormalizationError, normalize_generated_ids

from app.domain.job import DiagramType

_NUMBERED = re.compile(r"^([a-z]+)(\d+)$")


def normalize_ids(diagram_type: DiagramType, value: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """uml_schema's own repair of malformed relation/constraint ids — the same function training and evaluation
    apply to generated output, and only to generated output (edit and repair answers keep their ids)."""

    try:
        result = normalize_generated_ids(diagram_type, value)
    except IdNormalizationError:
        # Ambiguous: left as it is, so the schema check reports it and the repair round deals with it.
        return value, []
    return result.diagram, [f"id:{c.path}:{c.before}->{c.after}" for c in result.changes]


def _ids(items: Any) -> set[str]:
    return (
        {item["id"] for item in items if isinstance(item, dict) and isinstance(item.get("id"), str)}
        if isinstance(items, list)
        else set()
    )


def cascade_deletes(
    diagram_type: DiagramType, current: dict[str, Any], edited: dict[str, Any]
) -> tuple[dict[str, Any], list[str]]:
    """Edit only: what the model deleted takes its dependants with it. A relation whose end, or a constraint whose
    target, was in the current diagram and is gone from the edited one is dropped (a constraint on a dropped relation
    too). References to ids that never existed are left for lint to report."""

    nodes = ("actors", "useCases") if diagram_type == "usecase" else ("classes",)
    before = set().union(*(_ids(current.get(n)) for n in nodes), _ids(current.get("relations")))
    after = set().union(*(_ids(edited.get(n)) for n in nodes), _ids(edited.get("relations")))
    deleted = before - after
    if not deleted:
        return edited, []
    result = copy.deepcopy(edited)
    fixes: list[str] = []
    relations = result.get("relations")
    if isinstance(relations, list):
        kept = []
        for relation in relations:
            if isinstance(relation, dict) and (relation.get("from") in deleted or relation.get("to") in deleted):
                deleted.add(str(relation.get("id")))
                fixes.append(f"cascade:relation:{relation.get('id')}")
            else:
                kept.append(relation)
        result["relations"] = kept
    constraints = result.get("constraints")
    if isinstance(constraints, list):
        kept = []
        for constraint in constraints:
            if isinstance(constraint, dict) and constraint.get("target") in deleted:
                fixes.append(f"cascade:constraint:{constraint.get('id')}")
            else:
                kept.append(constraint)
        result["constraints"] = kept
    return result, fixes


def enum_dependencies(diagram: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Class diagram, canonical form: an attribute typed with an enum needs a dependency from its class to the enum,
    and a dependency to an enum needs such an attribute (lint `enum-dependency`). The editor derives these edges the
    same way; here the missing ones are added (next free `e` id) and the unbacked ones removed, together with
    constraints on them."""

    enums = {c["name"]: c["id"] for c in diagram["classes"] if c["kind"] == "enum"}
    if not enums:
        return diagram, []
    result = copy.deepcopy(diagram)
    by_id = {c["id"]: c for c in result["classes"]}
    fixes: list[str] = []

    removed: set[str] = set()
    kept = []
    for relation in result["relations"]:
        target = by_id.get(relation["to"])
        source = by_id.get(relation["from"])
        if (
            relation["type"] == "dependency"
            and target is not None
            and source is not None
            and target["kind"] == "enum"
            and target["name"] not in {a["type"] for a in source["attributes"]}
        ):
            removed.add(relation["id"])
            fixes.append(f"enum-dependency:remove:{relation['id']}")
        else:
            kept.append(relation)
    result["relations"] = kept
    if removed:
        result["constraints"] = [k for k in result["constraints"] if k["target"] not in removed]

    numbers = [int(m.group(2)) for r in diagram["relations"] if (m := _NUMBERED.match(r["id"])) and m.group(1) == "e"]
    next_number = max(numbers, default=0) + 1
    for cls in result["classes"]:
        for attribute in cls["attributes"]:
            enum_id = enums.get(attribute["type"])
            if enum_id is None:
                continue
            if any(
                r["type"] == "dependency" and r["from"] == cls["id"] and r["to"] == enum_id for r in result["relations"]
            ):
                continue
            relation = {"id": f"e{next_number}", "type": "dependency", "from": cls["id"], "to": enum_id}
            next_number += 1
            result["relations"].append(relation)
            fixes.append(f"enum-dependency:add:{relation['id']}:{cls['id']}->{enum_id}")
    return result, fixes
