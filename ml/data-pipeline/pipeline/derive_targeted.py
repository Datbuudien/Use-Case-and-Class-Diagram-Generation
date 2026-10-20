"""Targeted derived records (W8 part 3): edit and repair cases for the failure families of the v3 decision record.

Same contract as ``derive.py``: one side of every pair is the accepted, judged diagram, the other is built by code,
both edit sides are lint-clean, ids follow the web export (``derive._finish``), and a repair's ``errors`` are exactly
``lint_*`` of the broken diagram. The slices (``ml/eval/reports/w8-v3-decision.json``, ``failureFamilies[].actions``):

- ``add-actor``: the instruction only adds an actor, together with the use cases that only it reaches, to a diagram
  that keeps every other element (product edits removed elements nobody asked to remove);
- ``add-usecase`` / ``add-relation``: the same add-only shape for a use case (with the use cases only it reaches) or
  for one relation whose absence keeps the diagram clean;
- ``delete-node``: an actor or use case is removed with every relation, constraint and use case that depends on it,
  so no relation is left pointing at a deleted element (``missing-endpoint``);
- ``orphan-usecase``: 1-2 use cases lose the association or include/extend that connected them; the target restores
  that link from the accepted diagram, never deletes the use case;
- ``enum-relation``: an enum takes part in an association (a dependency turned into one, or one added next to it);
- ``unknown-type``: a parameter typed with an external system that is only an actor, or an attribute typed with an
  undeclared name.
"""

from __future__ import annotations

import copy
import re
from typing import Any

from uml_schema import lint_class, lint_usecase

from .derive import (
    Change,
    EditPair,
    RepairCase,
    _changed,
    _finish,
    _rank,
    _size,
    remove_element,
)

Diagram = dict[str, Any]
LIMIT = 0.35  # an add-only bundle (actor + the use cases only it reaches) is larger than a single edit
MAX_BUNDLE = 3  # use cases that may come or go together with the node an edit is about
MAX_MENTIONS = 6  # existing elements a new node links to; more makes the instruction a list


def _orphans(diagram: Diagram) -> list[str]:
    return [e["path"][len("usecase.useCases["):-1] for e in lint_usecase(diagram) if e["code"] == "orphan-usecase"]


def _without_bundle(diagram: Diagram, node_id: str) -> tuple[Diagram, list[str]] | None:
    """Remove a node and then every use case it alone made reachable (repeatedly), or None if that is too many."""

    out = remove_element(diagram, "usecase", node_id)
    extra: list[str] = []
    while orphans := sorted(_orphans(out)):
        extra += orphans
        if len(extra) > MAX_BUNDLE:
            return None
        for orphan in orphans:
            out = remove_element(out, "usecase", orphan)
    return out, extra


def _bundle_changes(diagram: Diagram, ids: list[str], op: str) -> list[Change] | None:
    """One change per node of the bundle; each names the remaining elements it links to."""

    names = {i["id"]: i for i in diagram["actors"] + diagram["useCases"]}
    bundle = set(ids)
    changes = []
    for node_id in ids:
        node = names[node_id]
        others = [names[r["to"] if r["from"] == node_id else r["from"]]["name"] for r in diagram["relations"]
                  if node_id in (r["from"], r["to"]) and not {r["from"], r["to"]} <= bundle]
        mentions = list(dict.fromkeys(others))
        if len(mentions) > MAX_MENTIONS:
            return None
        if op == "remove":  # removing a node implies its links (as in derive.py); only adding must say what it joins
            mentions = []
        if node_id.startswith("a"):
            changes.append(Change(op, "actor", node["name"], f"{node['name']} ({node['kind']})", mentions))
        else:
            changes.append(Change(op, "useCase", node["name"], f"{node['name']}: {node['description']}", mentions))
    return changes


def _bounded(before: Diagram, after: Diagram, total: int) -> bool:
    changed = _changed(before, after, "usecase")
    return 0 < changed <= LIMIT * total and not lint_usecase(before) and not lint_usecase(after)


def node_edit(diagram: Diagram, op: str, element: str, seed: str) -> EditPair | None:
    """op create: before = D minus the node bundle, after = D; op delete: the reverse. element: actor | useCase."""

    key = "actors" if element == "actor" else "useCases"
    total = _size(diagram, "usecase")
    for node in sorted(diagram[key], key=lambda n: _rank(seed, "node", op, n["id"])):
        built = _without_bundle(diagram, node["id"])
        if built is None:
            continue
        reduced, extra = built
        changes = _bundle_changes(diagram, [node["id"], *extra], "add" if op == "create" else "remove")
        if changes is None:
            continue
        before, after = (reduced, diagram) if op == "create" else (diagram, reduced)
        if _bounded(before, after, total):
            return _finish("usecase", op, "node", before, after, changes)
    return None


def relation_edit(diagram: Diagram, seed: str) -> EditPair | None:
    """Add one relation whose absence still leaves a clean diagram (a second actor of a use case, include, extend...)."""

    from .derive import _change_for

    total = _size(diagram, "usecase")
    for relation in sorted(diagram["relations"], key=lambda r: _rank(seed, "relation", r["id"])):
        before = remove_element(diagram, "usecase", relation["id"])
        if _bounded(before, diagram, total):
            return _finish("usecase", "create", "relation", before, diagram,
                           [_change_for(diagram, "usecase", "relation", relation["id"], "add")])
    return None


def richness(sample: dict[str, Any]) -> tuple[int, int, int]:
    """How close a use case diagram is to the product edits: several actors, generalizations and constraints."""

    u = sample["usecase"]
    generalizations = sum(r["type"] == "generalization" for r in u["relations"])
    return (min(len(u["actors"]), 4), min(generalizations, 1), min(len(u["constraints"]), 2))


def product_likeness(slice_name: str, sample: dict[str, Any]) -> int:
    """1 when a source has the situation the product failed on for this repair slice, else 0.

    orphan-usecase: a use case reached only through include/extend, or a secondary actor (the product's orphans sat in
    such diagrams); unknown-type: a secondary actor that is not a declared class (the product typed a parameter with
    it). Without this preference a random pick lands mostly on diagrams with plain single associations.
    """

    u = sample["usecase"]
    secondary = [a for a in u["actors"] if a["kind"] == "secondary"]
    if slice_name == "orphan-usecase":
        associated = {r["to"] for r in u["relations"] if r["type"] == "association"}
        return int(bool(secondary) or any(x["id"] not in associated for x in u["useCases"]))
    if slice_name == "unknown-type":
        declared = {c["name"].lower() for c in sample["class"]["classes"]}
        return int(any(_pascal(a["name"]).lower() not in declared for a in secondary))
    return 0


# ---------------------------------------------------------------- repairs


def _targeted_relations(diagram: Diagram) -> set[str]:
    return {k["target"] for k in diagram["constraints"]}


def _orphan_cuts(diagram: Diagram) -> list[tuple[str, str, list[str]]]:
    """(use case id, variant, relation ids whose removal leaves exactly it unreachable)."""

    kinds = {a["id"]: a["kind"] for a in diagram["actors"]}
    pinned = _targeted_relations(diagram)
    cuts = []
    for use_case in diagram["useCases"]:
        u = use_case["id"]
        assoc = [r for r in diagram["relations"] if r["type"] == "association" and r["to"] == u]
        reached = [r for r in diagram["relations"]
                   if (r["type"] == "include" and r["to"] == u) or (r["type"] == "extend" and r["from"] == u)]
        if assoc and not reached:
            variant = ("secondary-actor" if all(kinds.get(r["from"]) == "secondary" for r in assoc)
                       else "several-actors" if len(assoc) > 1 else "association")
            cut = assoc
        elif reached and not assoc:
            variant, cut = ("include" if reached[0]["type"] == "include" else "extend"), reached
        else:
            continue
        ids = [r["id"] for r in cut]
        if pinned & set(ids):
            continue
        trial = copy.deepcopy(diagram)
        trial["relations"] = [r for r in trial["relations"] if r["id"] not in ids]
        if _orphans(trial) == [u] and {e["code"] for e in lint_usecase(trial)} == {"orphan-usecase"}:
            cuts.append((u, variant, ids))
    return cuts


def orphan_repair(diagram: Diagram, seed: str, count: int) -> tuple[RepairCase, list[str]] | None:
    # the plain single association is the variant every diagram has: take the rarer ones first
    cuts = sorted(_orphan_cuts(diagram), key=lambda c: (c[1] == "association", _rank(seed, "orphan", c[0])))
    broken = copy.deepcopy(diagram)
    variants: list[str] = []
    for _, variant, ids in cuts:
        if len(variants) == count:
            break
        trial = copy.deepcopy(broken)
        trial["relations"] = [r for r in trial["relations"] if r["id"] not in ids]
        errors = lint_usecase(trial)
        if {e["code"] for e in errors} == {"orphan-usecase"} and len(errors) == len(variants) + 1:
            broken = trial
            variants.append(variant)
    if len(variants) != count:
        return None
    return RepairCase("usecase", "structural", ["orphan-usecase"], broken, copy.deepcopy(diagram), lint_usecase(broken)), variants


def _next_relation_id(diagram: Diagram) -> str:
    return f"e{max((int(r['id'][1:]) for r in diagram['relations']), default=0) + 1}"


def enum_relation_repair(diagram: Diagram, seed: str) -> tuple[RepairCase, list[str]] | None:
    kinds = {c["id"]: c["kind"] for c in diagram["classes"]}
    deps = [r for r in diagram["relations"] if r["type"] == "dependency" and kinds[r["to"]] == "enum"]
    for dep in sorted(deps, key=lambda r: _rank(seed, "enum", r["id"])):
        for variant in sorted(("dependency-as-association", "extra-association"), key=lambda v: _rank(seed, v, dep["id"])):
            broken = copy.deepcopy(diagram)
            if variant == "dependency-as-association":
                edge = next(r for r in broken["relations"] if r["id"] == dep["id"])
                edge.update({"type": "association", "fromMultiplicity": "0..*", "toMultiplicity": "1"})
            else:
                broken["relations"].append({"id": _next_relation_id(broken), "type": "association", "from": dep["from"],
                                            "to": dep["to"], "fromMultiplicity": "0..*", "toMultiplicity": "1"})
            errors = lint_class(broken)
            if errors and {e["code"] for e in errors} <= {"enum-relation", "enum-dependency"} and any(
                e["code"] == "enum-relation" for e in errors
            ):
                return RepairCase("class", "structural", ["enum-relation"], broken, copy.deepcopy(diagram), errors), [variant]
    return None


def _pascal(name: str) -> str:
    return "".join(w[:1].upper() + w[1:] for w in re.findall(r"[A-Za-z0-9]+", name))


UNDECLARED = (("email", "Email"), ("address", "Address"), ("phone", "PhoneNumber"), ("", "Text"))
UNDECLARED_BY_TYPE = {"decimal": "Money", "double": "Money", "DateTime": "Timestamp"}


def unknown_type_repair(
    sample: dict[str, Any], seed: str, *, prefer_external: bool = True
) -> tuple[RepairCase, list[str]] | None:
    """An external system (a secondary actor) used as a parameter type, or an attribute typed with an undeclared name.

    The product failure was the first kind, so it is preferred whenever the diagram allows it; ``prefer_external=False``
    keeps the attribute kind in the mix.
    """

    diagram = sample["class"]
    declared = {c["name"].lower() for c in diagram["classes"]}
    externals = [_pascal(a["name"]) for a in sample["usecase"]["actors"] if a["kind"] == "secondary"]
    externals = [t for t in externals if t and t.lower() not in declared]
    classes = sorted((c for c in diagram["classes"] if c["kind"] == "class"), key=lambda c: _rank(seed, "type", c["id"]))
    options = ["external-system-param"] if externals else []
    options.append("undeclared-attribute-type")
    if not prefer_external:
        options.reverse()
    for variant in options:
        for owner in classes:
            broken = copy.deepcopy(diagram)
            target = next(c for c in broken["classes"] if c["id"] == owner["id"])
            if variant == "external-system-param":
                type_name = min(externals, key=lambda t: _rank(seed, t))
                param = type_name[0].lower() + type_name[1:]
                methods = [m for m in target["methods"] if all(p["name"] != param for p in m["params"])]
                if not methods:
                    continue
                method = min(methods, key=lambda m: _rank(seed, owner["id"], m["name"]))
                method["params"].append({"name": param, "type": type_name})
            else:
                attributes = [a for a in target["attributes"]
                              if not a.get("isStatic") and (a["type"] == "String" or a["type"] in UNDECLARED_BY_TYPE)]
                if not attributes:
                    continue
                attribute = min(attributes, key=lambda a: _rank(seed, owner["id"], a["name"]))
                if attribute["type"] == "String":
                    new = next(t for hint, t in UNDECLARED if hint in attribute["name"].lower())
                else:
                    new = UNDECLARED_BY_TYPE[attribute["type"]]
                if new.lower() in declared:
                    continue
                attribute["type"] = new
            errors = lint_class(broken)
            if errors and {e["code"] for e in errors} == {"unknown-type"}:
                return RepairCase("class", "structural", ["unknown-type"], broken, copy.deepcopy(diagram), errors), [variant]
    return None


__all__ = ["enum_relation_repair", "node_edit", "orphan_repair", "product_likeness", "relation_edit", "richness",
           "unknown_type_repair"]
