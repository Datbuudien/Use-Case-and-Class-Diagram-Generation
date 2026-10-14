"""Derived records (PLAN 8.5): edit/CRUD pairs and repair cases built by code from accepted IR.

Edit pairs keep the accepted IR on one side so every element stays business-correct:
- create: before = IR without the element (cascade), after = IR;
- delete: before = IR, after = IR without the element (cascade);
- update: before = IR with one property perturbed, after = IR;
- mixed: two different operations on different elements of the same diagram.

IDs follow the web export: ``before`` (the current diagram) is numbered contiguously in order; in ``after``,
kept/updated elements keep their ids, new elements take the next unused id, deleted ones leave a gap. Both sides
are lint-clean and the change stays within 20% (single) / 35% (mixed) of the elements.

Repair cases inject 1-3 controlled faults into one diagram; the target is the original diagram:
- structural: lint reports them; ``errors`` is exactly ``lint_usecase``/``lint_class`` of the broken diagram;
- semantic: lint-clean faults that contradict the requirements (``errors`` = []), confirmed later by a judge.
"""

from __future__ import annotations

import copy
import hashlib
import re
from dataclasses import dataclass, field
from typing import Any, Callable

from uml_schema import lint_class, lint_usecase

Diagram = dict[str, Any]
PREFIX = {
    "usecase": (("actors", "a"), ("useCases", "uc"), ("relations", "r"), ("constraints", "k")),
    "class": (("classes", "c"), ("relations", "e"), ("constraints", "k")),
}
LINT = {"usecase": lint_usecase, "class": lint_class}
OPS = ("create", "delete", "update", "mixed")
SINGLE_LIMIT, MIXED_LIMIT = 0.20, 0.35


def _rank(seed: str, *parts: object) -> str:
    return hashlib.sha256(":".join([seed, *map(str, parts)]).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- identity, ids


def _refs(diagram: Diagram, kind: str) -> None:
    """Assert every reference resolves (internal helper for tests and generated pairs)."""

    ids = {item["id"] for key, _ in PREFIX[kind] for item in diagram[key]}
    for relation in diagram["relations"]:
        assert relation["from"] in ids and relation["to"] in ids
    for constraint in diagram["constraints"]:
        assert constraint["target"] in ids


def _rewrite(diagram: Diagram, kind: str, mapping: dict[str, str]) -> Diagram:
    out = copy.deepcopy(diagram)
    for key, _ in PREFIX[kind]:
        for item in out[key]:
            item["id"] = mapping[item["id"]]
    for relation in out["relations"]:
        relation["from"], relation["to"] = mapping[relation["from"]], mapping[relation["to"]]
    for constraint in out["constraints"]:
        constraint["target"] = mapping[constraint["target"]]
    return out


def renumber(diagram: Diagram, kind: str) -> tuple[Diagram, dict[str, str]]:
    """Contiguous ids in list order per prefix, exactly as the web export assigns them."""

    mapping: dict[str, str] = {}
    for key, prefix in PREFIX[kind]:
        for index, item in enumerate(diagram[key], start=1):
            mapping[item["id"]] = f"{prefix}{index}"
    return _rewrite(diagram, kind, mapping), mapping


def align_after(after: Diagram, kind: str, before_mapping: dict[str, str]) -> Diagram:
    """Kept elements keep their before-ids; new elements take the next unused id per prefix; gaps stay."""

    mapping = dict(before_mapping)
    for key, prefix in PREFIX[kind]:
        used = [int(v[len(prefix):]) for k, v in before_mapping.items() if v.startswith(prefix) and v[len(prefix):].isdigit()
                and _prefix_of(v) == prefix]
        next_number = max(used, default=0) + 1
        for item in after[key]:
            if item["id"] not in mapping:
                mapping[item["id"]] = f"{prefix}{next_number}"
                next_number += 1
    return _rewrite(after, kind, mapping)


def _prefix_of(identifier: str) -> str:
    return re.match(r"[a-z]+", identifier).group(0)  # type: ignore[union-attr]


# ---------------------------------------------------------------- cascading removal


def _type_refs(type_name: str, class_name: str) -> bool:
    return type_name == class_name or type_name == f"List<{class_name}>"


def remove_element(diagram: Diagram, kind: str, element_id: str) -> Diagram:
    """Remove a node, relation or constraint and everything that depends on it."""

    out = copy.deepcopy(diagram)
    gone = {element_id}
    if kind == "class":
        victim = next((c for c in out["classes"] if c["id"] == element_id), None)
        if victim is not None:
            for other in out["classes"]:
                other["attributes"] = [a for a in other["attributes"] if not _type_refs(a["type"], victim["name"])]
                other["methods"] = [
                    m for m in other["methods"]
                    if not _type_refs(m["returnType"], victim["name"])
                    and not any(_type_refs(p["type"], victim["name"]) for p in m["params"])
                ]
            out["classes"] = [c for c in out["classes"] if c["id"] != element_id]
    else:
        for key in ("actors", "useCases"):
            out[key] = [item for item in out[key] if item["id"] != element_id]
    dropped = {r["id"] for r in out["relations"] if r["id"] in gone or r["from"] in gone or r["to"] in gone}
    out["relations"] = [r for r in out["relations"] if r["id"] not in dropped]
    gone |= dropped
    out["constraints"] = [k for k in out["constraints"] if k["id"] not in gone and k["target"] not in gone]
    if kind == "class":  # an enum left without any attribute using it also loses its dependency edge
        typed = {a["type"] for c in out["classes"] for a in c["attributes"]}
        names = {c["id"]: c for c in out["classes"]}
        out["relations"] = [
            r for r in out["relations"]
            if not (r["type"] == "dependency" and names[r["to"]]["kind"] == "enum" and names[r["to"]]["name"] not in typed)
        ]
    return out


def remove_member(diagram: Diagram, class_id: str, member: str, name: str) -> Diagram:
    out = copy.deepcopy(diagram)
    owner = next(c for c in out["classes"] if c["id"] == class_id)
    key = "attributes" if member == "attribute" else "methods"
    owner[key] = [m for m in owner[key] if m["name"] != name]
    return out


# ---------------------------------------------------------------- perturbations for "update"

VERB_SWAPS = {
    "Create": "Add", "Add": "Create", "View": "Display", "Display": "View", "Update": "Edit", "Edit": "Update",
    "Delete": "Remove", "Remove": "Delete", "Submit": "Send", "Register": "Enroll", "Approve": "Accept",
    "Cancel": "Abort", "Search": "Find", "Find": "Search", "Manage": "Handle", "Book": "Reserve",
    "Reserve": "Book", "Track": "Monitor", "Monitor": "Track", "Record": "Log", "Log": "Record",
    "Issue": "Generate", "Generate": "Issue", "Schedule": "Plan", "Review": "Check", "Process": "Handle",
}
TYPE_SWAPS = {"int": "String", "double": "String", "decimal": "double", "Date": "String", "DateTime": "Date",
              "boolean": "String", "long": "int"}
MULT_SWAPS = {"0..*": "1..*", "1..*": "0..*", "1": "0..1", "0..1": "1"}


@dataclass
class Change:
    op: str  # add | remove | update
    element: str  # actor | useCase | relation | constraint | class | enum | attribute | method
    name: str  # name the instruction must mention
    detail: str = ""
    mentions: list[str] = field(default_factory=list)  # extra names the instruction must mention


def _uc_names(diagram: Diagram) -> dict[str, str]:
    return {i["id"]: i["name"] for i in diagram["actors"] + diagram["useCases"]}


def _cl_names(diagram: Diagram) -> dict[str, str]:
    return {c["id"]: c["name"] for c in diagram["classes"]}


def _describe_relation(relation: dict[str, Any], names: dict[str, str]) -> tuple[str, list[str]]:
    a, b = names[relation["from"]], names[relation["to"]]
    return f"{relation['type']} {a} -> {b}", [a, b]


def _describe_constraint(constraint: dict[str, Any], names: dict[str, str]) -> tuple[str, list[str]]:
    target = names.get(constraint["target"])
    return f"{constraint['category']} on {target or constraint['target']}: {constraint['text']}", [target] if target else []


def candidates(diagram: Diagram, kind: str) -> list[tuple[str, str, Any]]:
    """(family, element kind, handle) for every element an edit could touch."""

    out: list[tuple[str, str, Any]] = []
    if kind == "usecase":
        out += [("node", "actor", a["id"]) for a in diagram["actors"]]
        out += [("node", "useCase", u["id"]) for u in diagram["useCases"]]
    else:
        for c in diagram["classes"]:
            out.append(("node", "enum" if c["kind"] == "enum" else "class", c["id"]))
            out += [("member", "attribute", (c["id"], a["name"])) for a in c["attributes"]]
            out += [("member", "method", (c["id"], m["name"])) for m in c["methods"]]
    out += [("relation", "relation", r["id"]) for r in diagram["relations"]]
    out += [("constraint", "constraint", k["id"]) for k in diagram["constraints"]]
    return out


def _without(diagram: Diagram, kind: str, element: str, handle: Any) -> Diagram:
    if element in {"attribute", "method"}:
        return remove_member(diagram, handle[0], element, handle[1])
    return remove_element(diagram, kind, handle)


def _change_for(diagram: Diagram, kind: str, element: str, handle: Any, op: str) -> Change:
    names = _uc_names(diagram) if kind == "usecase" else _cl_names(diagram)
    if element in {"attribute", "method"}:
        owner = names[handle[0]]
        return Change(op, element, handle[1], f"{owner}.{handle[1]}", [owner])
    if element == "relation":
        relation = next(r for r in diagram["relations"] if r["id"] == handle)
        detail, mentions = _describe_relation(relation, names)
        return Change(op, element, mentions[0], detail, mentions[1:])
    if element == "constraint":
        constraint = next(k for k in diagram["constraints"] if k["id"] == handle)
        detail, mentions = _describe_constraint(constraint, names)
        return Change(op, element, mentions[0] if mentions else "", detail)
    return Change(op, element, names[handle])


def _perturb(diagram: Diagram, kind: str, element: str, handle: Any) -> tuple[Diagram, Change] | None:
    """A plausible 'wrong' earlier version of one element; the update restores the accepted value."""

    before = copy.deepcopy(diagram)
    names = _uc_names(diagram) if kind == "usecase" else _cl_names(diagram)
    if element == "useCase":
        item = next(u for u in before["useCases"] if u["id"] == handle)
        verb, _, rest = item["name"].partition(" ")
        if verb not in VERB_SWAPS or not rest:
            return None
        old = f"{VERB_SWAPS[verb]} {rest}"
        if any(x["name"].lower() == old.lower() for x in before["useCases"] + before["actors"]):
            return None
        item["name"] = old
        return before, Change("update", "useCase", item["name"], f"rename use case '{old}' to '{names[handle]}'", [names[handle]])
    if element == "class":
        item = next(c for c in before["classes"] if c["id"] == handle)
        new = item["name"]
        old = new + ("Info" if not new.endswith(("Info", "Record")) else "Data")
        if any(c["name"].lower() == old.lower() for c in before["classes"]):
            return None
        for c in before["classes"]:  # every type reference follows the old name
            for a in c["attributes"]:
                a["type"] = a["type"].replace(new, old) if _type_refs(a["type"], new) else a["type"]
            for m in c["methods"]:
                m["returnType"] = m["returnType"].replace(new, old) if _type_refs(m["returnType"], new) else m["returnType"]
                for p in m["params"]:
                    p["type"] = p["type"].replace(new, old) if _type_refs(p["type"], new) else p["type"]
        item["name"] = old
        if any(re.search(rf"\b{re.escape(new)}\b", k["text"]) for k in before["constraints"]):
            return None  # constraint text would name the new class while the diagram still has the old one
        return before, Change("update", "class", old, f"rename class {old} to {new}", [new])
    if element == "attribute":
        owner = next(c for c in before["classes"] if c["id"] == handle[0])
        attribute = next(a for a in owner["attributes"] if a["name"] == handle[1])
        if attribute.get("isStatic") or attribute["type"] not in TYPE_SWAPS:
            return None
        old = TYPE_SWAPS[attribute["type"]]
        new = attribute["type"]
        attribute["type"] = old
        return before, Change("update", "attribute", handle[1], f"change type of {owner['name']}.{handle[1]} from {old} to {new}",
                              [owner["name"]])
    if element == "method":
        owner = next(c for c in before["classes"] if c["id"] == handle[0])
        method = next(m for m in owner["methods"] if m["name"] == handle[1])
        head = re.match(r"[a-z]+", method["name"]).group(0)  # type: ignore[union-attr]
        swap = VERB_SWAPS.get(head.capitalize())
        if not swap:
            return None
        old = swap.lower() + method["name"][len(head):]
        if any(m["name"] == old for m in owner["methods"]) or any(re.search(rf"\b{re.escape(method['name'])}\b", k["text"])
                                                                   for k in before["constraints"]):
            return None
        method["name"] = old
        return before, Change("update", "method", old, f"rename method {owner['name']}.{old} to {handle[1]}",
                              [owner["name"], handle[1]])
    if element == "relation":
        relation = next(r for r in before["relations"] if r["id"] == handle)
        if relation["type"] in {"association", "aggregation", "composition"} and relation.get("toMultiplicity") in MULT_SWAPS:
            new = relation["toMultiplicity"]
            relation["toMultiplicity"] = MULT_SWAPS[new]
            a, b = names[relation["from"]], names[relation["to"]]
            return before, Change("update", "relation", a,
                                  f"change multiplicity at the {b} end of {a} -> {b} from {relation['toMultiplicity']} to {new}", [b])
        return None
    if element == "constraint":
        constraint = next(k for k in before["constraints"] if k["id"] == handle)
        alternatives = {"precondition": "invariant", "invariant": "precondition", "postcondition": "invariant",
                        "uniqueness": "invariant", "authorization": "precondition"}
        if constraint["category"] not in alternatives:
            return None
        new = constraint["category"]
        constraint["category"] = alternatives[new]
        target = names.get(constraint["target"], constraint["target"])
        return before, Change("update", "constraint", target,
                              f"change category of the constraint on {target} ('{constraint['text']}') from "
                              f"{constraint['category']} to {new}")
    if element == "actor":
        actor = next(a for a in before["actors"] if a["id"] == handle)
        new = actor["kind"]
        actor["kind"] = "secondary" if new == "primary" else "primary"
        return before, Change("update", "actor", actor["name"], f"make actor {actor['name']} {new} instead of {actor['kind']}")
    return None


# ---------------------------------------------------------------- pairs


def _size(diagram: Diagram, kind: str) -> int:
    count = sum(len(diagram[key]) for key, _ in PREFIX[kind])
    if kind == "class":
        count += sum(len(c["attributes"]) + len(c["methods"]) for c in diagram["classes"])
    return count


def _changed(before: Diagram, after: Diagram, kind: str) -> int:
    """Elements added, removed or modified, members included (identity = accepted id / member name)."""

    def index(diagram: Diagram) -> dict[str, Any]:
        rows: dict[str, Any] = {}
        for key, _ in PREFIX[kind]:
            for item in diagram[key]:
                core = {k: v for k, v in item.items() if k not in {"attributes", "methods"}}
                rows[item["id"]] = core
                for member in ("attributes", "methods"):
                    for m in item.get(member, []):
                        rows[f"{item['id']}.{member}.{m['name']}"] = m
        return rows

    a, b = index(before), index(after)
    return sum(1 for key in a.keys() | b.keys() if a.get(key) != b.get(key))


@dataclass
class EditPair:
    kind: str
    op: str
    family: str
    before: Diagram  # renumbered current diagram
    after: Diagram  # aligned target
    changes: list[Change]


def _clean(diagram: Diagram, kind: str) -> bool:
    return not LINT[kind](diagram)


def _members_elsewhere(diagram: Diagram, class_id: str) -> list[Any]:
    return [(c["id"], c["attributes"], c["methods"]) for c in diagram["classes"] if c["id"] != class_id]


def _single(diagram: Diagram, kind: str, op: str, cand: tuple[str, str, Any]) -> tuple[Diagram, Diagram, Change] | None:
    family, element, handle = cand
    if element in {"class", "enum"} and op in {"create", "delete"}:
        reduced = _without(diagram, kind, element, handle)
        if _members_elsewhere(reduced, handle) != _members_elsewhere(diagram, handle):
            return None  # keep node edits focused: no member of another class may change with it
    if op == "delete":
        after = _without(diagram, kind, element, handle)
        return (diagram, after, _change_for(diagram, kind, element, handle, "remove")) if after != diagram else None
    if op == "create":
        before = _without(diagram, kind, element, handle)
        return (before, diagram, _change_for(diagram, kind, element, handle, "add")) if before != diagram else None
    perturbed = _perturb(diagram, kind, element, handle)
    if perturbed is None:
        return None
    before, change = perturbed
    return before, diagram, change


def make_edit(diagram: Diagram, kind: str, op: str, family: str, seed: str) -> EditPair | None:
    """One edit pair for this (diagram kind, op, family), or None when no candidate satisfies every rule."""

    pool = sorted(candidates(diagram, kind), key=lambda c: _rank(seed, kind, op, c[1], c[2]))
    total = _size(diagram, kind)
    if op != "mixed":
        for cand in pool:
            if cand[0] != family:
                continue
            built = _single(diagram, kind, op, cand)
            if built is None:
                continue
            before, after, change = built
            if not (_clean(before, kind) and _clean(after, kind)):
                continue
            if _changed(before, after, kind) > SINGLE_LIMIT * total or _changed(before, after, kind) == 0:
                continue
            return _finish(kind, op, family, before, after, [change])
        return None
    # mixed: two different operations on two different elements x (this family) and y (any family), D = accepted:
    #   create x + delete y: before = D - x,             after = D - y
    #   create x + update y: before = perturb(D - x, y), after = D
    #   update x + delete y: before = perturb(D, x),     after = D - y
    def has(d: Diagram, cand: tuple[str, str, Any]) -> bool:
        return any(c[1:] == cand[1:] for c in candidates(d, kind))

    for x in pool:
        if x[0] != family:
            continue
        for y in pool:
            if y[1:] == x[1:] or (isinstance(x[2], tuple) and isinstance(y[2], tuple) and x[2][0] == y[2][0] and x[1] == y[1]):
                continue
            for combo in sorted(("create+delete", "create+update", "update+delete"), key=lambda c: _rank(seed, c, x[2], y[2])):
                if combo == "create+delete":
                    before, after = _without(diagram, kind, x[1], x[2]), _without(diagram, kind, y[1], y[2])
                    if not (has(before, y) and has(after, x)):
                        continue
                    changes = [_change_for(diagram, kind, x[1], x[2], "add"), _change_for(diagram, kind, y[1], y[2], "remove")]
                elif combo == "create+update":
                    reduced = _without(diagram, kind, x[1], x[2])
                    if not has(reduced, y):
                        continue
                    perturbed = _perturb(reduced, kind, y[1], y[2])
                    if perturbed is None:
                        continue
                    before, after = perturbed[0], diagram
                    changes = [_change_for(diagram, kind, x[1], x[2], "add"), perturbed[1]]
                else:
                    perturbed = _perturb(diagram, kind, x[1], x[2])
                    if perturbed is None:
                        continue
                    before, after = perturbed[0], _without(diagram, kind, y[1], y[2])
                    if not has(after, x) or _without(before, kind, y[1], y[2]) == before:
                        continue
                    changes = [perturbed[1], _change_for(diagram, kind, y[1], y[2], "remove")]
                if not (_clean(before, kind) and _clean(after, kind)):
                    continue
                changed = _changed(before, after, kind)
                if changed < 2 or changed > MIXED_LIMIT * total:
                    continue
                return _finish(kind, "mixed", family, before, after, changes)
    return None


def _finish(kind: str, op: str, family: str, before: Diagram, after: Diagram, changes: list[Change]) -> EditPair:
    numbered, mapping = renumber(before, kind)
    aligned = align_after(after, kind, mapping)
    if not (_clean(numbered, kind) and _clean(aligned, kind)):
        raise ValueError("renumbering broke lint")  # cannot happen: ids are rewritten consistently
    return EditPair(kind, op, family, numbered, aligned, changes)


def structured_diff(before: Diagram, after: Diagram, kind: str) -> list[dict[str, Any]]:
    """Every added / removed / updated element between aligned diagrams (same id = same element), with names."""

    def names(d: Diagram) -> dict[str, str]:
        return _uc_names(d) if kind == "usecase" else _cl_names(d)

    def label(item: dict[str, Any], key: str, d: Diagram) -> str:
        n = names(d)
        if key == "relations":
            text = f"{item['type']} {n[item['from']]} -> {n[item['to']]}"
            if item.get("fromMultiplicity") or item.get("toMultiplicity"):
                text += f" [{item.get('fromMultiplicity')} .. {item.get('toMultiplicity')}]"
            return text + (f" (condition: {item['condition']})" if item.get("condition") else "")
        if key == "constraints":
            return f"{item['category']} on {n.get(item['target'], item['target'])}: {item['text']}"
        if key == "classes":  # an added or removed classifier is described with its content
            parts = [f"{item['kind']} {item['name']}" + (" (abstract)" if item.get("isAbstract") and item["kind"] == "class" else "")]
            if item.get("literals"):
                parts.append("literals " + ", ".join(item["literals"]))
            if item["attributes"]:
                parts.append("attributes " + ", ".join(f"{a['name']}: {a['type']}" for a in item["attributes"]))
            if item["methods"]:
                parts.append("methods " + ", ".join(f"{m['name']}()" for m in item["methods"]))
            return "; ".join(parts)
        if key == "actors":
            return f"{item['name']} ({item['kind']})"
        if key == "useCases":
            return f"{item['name']}: {item['description']}"
        return item["name"]

    out: list[dict[str, Any]] = []
    for key, _ in PREFIX[kind]:
        old = {i["id"]: i for i in before[key]}
        new = {i["id"]: i for i in after[key]}
        element = {"actors": "actor", "useCases": "use case", "classes": "class", "relations": "relation",
                   "constraints": "constraint"}[key]
        for identifier in [i["id"] for i in before[key]] + [i["id"] for i in after[key] if i["id"] not in old]:
            a, b = old.get(identifier), new.get(identifier)
            if a == b:
                continue
            if a is None:
                out.append({"change": "add", "element": element, "what": label(b, key, after)})
            elif b is None:
                out.append({"change": "remove", "element": element, "what": label(a, key, before)})
            elif key == "classes":
                if {k: v for k, v in a.items() if k not in {"attributes", "methods"}} != {
                    k: v for k, v in b.items() if k not in {"attributes", "methods"}
                }:
                    out.append({"change": "update", "element": "class", "what": f"{a['name']} -> {b['name']}"})
                for member in ("attributes", "methods"):
                    am = {m["name"]: m for m in a[member]}
                    bm = {m["name"]: m for m in b[member]}
                    word = member[:-1]
                    for name in [m["name"] for m in a[member]] + [m["name"] for m in b[member] if m["name"] not in am]:
                        x, y = am.get(name), bm.get(name)
                        if x == y:
                            continue
                        if x is None:
                            out.append({"change": "add", "element": word, "what": f"{b['name']}.{name}", "value": y})
                        elif y is None:
                            out.append({"change": "remove", "element": word, "what": f"{a['name']}.{name}"})
                        else:
                            out.append({"change": "update", "element": word, "what": f"{b['name']}.{name}", "from": x, "to": y})
                # a renamed member shows as remove + add of the same class
            else:
                out.append({"change": "update", "element": element, "what": f"{label(a, key, before)} -> {label(b, key, after)}"})
    return out


# ---------------------------------------------------------------- repair


@dataclass
class RepairCase:
    kind: str
    mode: str  # structural | semantic
    faults: list[str]
    broken: Diagram
    target: Diagram
    errors: list[dict[str, str]]


def _structural_faults(kind: str) -> dict[str, Callable[[Diagram, str], bool]]:
    def first(items: list[dict[str, Any]], pred: Callable[[dict[str, Any]], bool]) -> dict[str, Any] | None:
        return next((i for i in items if pred(i)), None)

    def uc_extend_condition(d: Diagram, seed: str) -> bool:
        r = first(d["relations"], lambda r: r["type"] == "extend")
        if r is None:
            return False
        r.pop("condition", None)
        return True

    def uc_include_condition(d: Diagram, seed: str) -> bool:
        r = first(d["relations"], lambda r: r["type"] == "include")
        if r is None:
            return False
        r["condition"] = "always"
        return True

    def uc_dup_relation(d: Diagram, seed: str) -> bool:
        r = first(d["relations"], lambda r: r["type"] == "association")
        if r is None:
            return False
        d["relations"].append(dict(r, id=f"r{len(d['relations']) + 1}"))
        return True

    def uc_orphan(d: Diagram, seed: str) -> bool:
        linked = [u["id"] for u in d["useCases"]
                  if sum(1 for r in d["relations"] if r["to"] == u["id"] and r["type"] == "association") == 1
                  and not any(u["id"] in (r["from"], r["to"]) for r in d["relations"] if r["type"] in {"include", "extend"})]
        if not linked:
            return False
        target = sorted(linked, key=lambda i: _rank(seed, i))[0]
        d["relations"] = [r for r in d["relations"] if not (r["type"] == "association" and r["to"] == target)]
        return True

    def uc_dup_name(d: Diagram, seed: str) -> bool:
        if len(d["useCases"]) < 2:
            return False
        d["useCases"][1]["name"] = d["useCases"][0]["name"]
        return True

    def cl_enum_dependency(d: Diagram, seed: str) -> bool:
        enums = {c["id"] for c in d["classes"] if c["kind"] == "enum"}
        r = first(d["relations"], lambda r: r["type"] == "dependency" and r["to"] in enums)
        if r is None:
            return False
        d["relations"].remove(r)
        return True

    def cl_multiplicity(d: Diagram, seed: str) -> bool:
        r = first(d["relations"], lambda r: r["type"] == "association" and "fromMultiplicity" in r)
        if r is None:
            return False
        r.pop("fromMultiplicity")
        return True

    def cl_composition_whole(d: Diagram, seed: str) -> bool:
        r = first(d["relations"], lambda r: r["type"] == "composition")
        if r is None:
            return False
        r["fromMultiplicity"] = "0..*"
        return True

    def cl_unknown_type(d: Diagram, seed: str) -> bool:
        for c in d["classes"]:
            a = first(c["attributes"], lambda a: a["type"] == "String")
            if a is not None:
                a["type"] = "Text"
                return True
        return False

    def cl_naming(d: Diagram, seed: str) -> bool:
        for c in d["classes"]:
            a = first(c["attributes"], lambda a: not a.get("isStatic") and len(a["name"]) > 1)
            if a is not None and c["kind"] != "enum":
                a["name"] = a["name"][0].upper() + a["name"][1:]
                return True
        return False

    def cl_literal(d: Diagram, seed: str) -> bool:
        e = first(d["classes"], lambda c: c["kind"] == "enum" and c.get("literals"))
        if e is None:
            return False
        e["literals"][0] = e["literals"][0].lower()
        return True

    def cl_static_default(d: Diagram, seed: str) -> bool:
        for c in d["classes"]:
            a = first(c["attributes"], lambda a: a.get("isStatic"))
            if a is not None:
                a.pop("defaultValue", None)
                return True
        return False

    if kind == "usecase":
        return {"extend-condition": uc_extend_condition, "condition-misuse": uc_include_condition,
                "dup-relation": uc_dup_relation, "orphan-usecase": uc_orphan, "dup-name": uc_dup_name}
    return {"enum-dependency": cl_enum_dependency, "multiplicity-required": cl_multiplicity,
            "composition-whole": cl_composition_whole, "unknown-type": cl_unknown_type, "naming": cl_naming,
            "literal-naming": cl_literal, "static-default": cl_static_default}


def make_structural_repair(diagram: Diagram, kind: str, seed: str, count: int) -> RepairCase | None:
    faults = _structural_faults(kind)
    broken = copy.deepcopy(diagram)
    applied: list[str] = []
    for name in sorted(faults, key=lambda n: _rank(seed, kind, n)):
        if len(applied) == count:
            break
        trial = copy.deepcopy(broken)
        if faults[name](trial, seed) and LINT[kind](trial) and len(LINT[kind](trial)) > len(LINT[kind](broken)):
            broken = trial
            applied.append(name)
    if len(applied) != count:
        return None
    return RepairCase(kind, "structural", applied, broken, copy.deepcopy(diagram), LINT[kind](broken))


SEMANTIC_FAMILIES = {
    "usecase": ("missing_stated_usecase", "invented_actor", "inverted_include_extend"),
    "class": ("invented_class", "invented_enum_literal", "invented_method", "invented_derived_attribute",
              "multiplicity_against_rule"),
}
# aggregation_composition_swap stays in the canary injectors but not here: requirements rarely state a lifecycle, so
# the swapped diagram seldom contradicts them (uml-v1 light review flagged 11 of 12).
# Plausible names a generator really invents (never marked as "unsupported" in their name): a training example must
# teach checking the requirements, not spotting a tell-tale token.
INVENTED_ACTORS = ("Auditor", "Supervisor", "Administrator", "Support Agent", "Compliance Officer", "Partner Service")
INVENTED_CLASSES = ("AuditLog", "Notification", "LoyaltyAccount", "Report", "Feedback", "Attachment", "Voucher")
INVENTED_METHODS = ("archive", "exportReport", "sendReminder", "duplicate", "suspend", "applyDiscount")
INVENTED_LITERALS = ("ARCHIVED", "SUSPENDED", "ON_HOLD", "EXPIRED", "REFUNDED", "ESCALATED")
INVENTED_DERIVED = (("loyaltyPoints", "int"), ("riskScore", "int"), ("priorityScore", "double"), ("discountRate", "double"))


def _words(text: str) -> set[str]:
    split = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", text)
    return {w.lower().rstrip("s") for w in re.findall(r"[A-Za-z]+", split)}


def _unmentioned(names: tuple[Any, ...], requirements: str, taken: set[str], seed: str) -> Any | None:
    """A candidate none of whose words occurs in the requirements or among existing names."""

    req = _words(requirements)
    for name in sorted(names, key=lambda n: _rank(seed, str(n))):
        text = name[0] if isinstance(name, tuple) else name
        if not (_words(text) & req) and text.lower() not in taken:
            return name
    return None


def _semantic_inject(sample: dict[str, Any], kind: str, family: str, seed: str) -> Diagram | None:
    from .canaries import _inject

    requirements = sample["requirements"]
    if family in {"missing_stated_usecase", "inverted_include_extend", "multiplicity_against_rule",
                  "aggregation_composition_swap"}:  # name-free injections: reuse the calibrated canary injectors
        injected = _inject(sample, family)
        return None if injected is None else injected[kind]
    d = copy.deepcopy(sample[kind])
    if family == "invented_actor":
        name = _unmentioned(INVENTED_ACTORS, requirements, {a["name"].lower() for a in d["actors"]}, seed)
        if name is None or not d["useCases"]:
            return None
        actor_id = f"a{len(d['actors']) + 1}"
        d["actors"].append({"id": actor_id, "name": name, "kind": "primary"})
        target = sorted(d["useCases"], key=lambda u: _rank(seed, u["id"]))[0]["id"]
        d["relations"].append({"id": f"r{len(d['relations']) + 1}", "type": "association", "from": actor_id, "to": target})
        return d
    classes = [c for c in d["classes"] if c["kind"] == "class"]
    if not classes:
        return None
    owner = sorted(classes, key=lambda c: _rank(seed, c["id"]))[0]
    if family == "invented_class":
        name = _unmentioned(INVENTED_CLASSES, requirements, {c["name"].lower() for c in d["classes"]}, seed)
        if name is None:
            return None
        class_id = f"c{len(d['classes']) + 1}"
        d["classes"].append({"id": class_id, "name": name, "kind": "class", "isAbstract": False,
                             "attributes": [{"name": "id", "type": "UUID", "visibility": "private"},
                                            {"name": "createdAt", "type": "DateTime", "visibility": "private"}],
                             "methods": []})
        d["relations"].append({"id": f"e{len(d['relations']) + 1}", "type": "association", "from": owner["id"],
                               "to": class_id, "fromMultiplicity": "1", "toMultiplicity": "0..*",
                               "label": name[0].lower() + name[1:] + "s"})
        return d
    if family == "invented_enum_literal":
        enums = [c for c in d["classes"] if c["kind"] == "enum"]
        if not enums:
            return None
        enum = sorted(enums, key=lambda c: _rank(seed, c["id"]))[0]
        literal = _unmentioned(INVENTED_LITERALS, requirements, {l.lower() for l in enum["literals"]}, seed)
        if literal is None:
            return None
        enum["literals"].append(literal)
        return d
    if family == "invented_method":
        method = _unmentioned(INVENTED_METHODS, requirements, {m["name"].lower() for m in owner["methods"]}, seed)
        if method is None:
            return None
        owner["methods"].append({"name": method, "returnType": "void", "visibility": "public", "params": []})
        return d
    if family == "invented_derived_attribute":
        pick = _unmentioned(INVENTED_DERIVED, requirements, {a["name"].lower() for a in owner["attributes"]}, seed)
        if pick is None:
            return None
        name, type_ = pick
        owner["attributes"].append({"name": name, "type": type_, "visibility": "private", "isDerived": True})
        d["constraints"].append({"id": f"k{len(d['constraints']) + 1}", "target": owner["id"], "category": "derivation",
                                 "text": f"{name} is recomputed from the record's history whenever it changes."})
        return d
    raise ValueError(f"unknown semantic family: {family}")


def make_semantic_repair(sample: dict[str, Any], kind: str, seed: str) -> RepairCase | None:
    """One lint-clean fault that contradicts the requirements, in a single diagram; confirmed later by a judge."""

    original = sample[kind]
    for family in sorted(SEMANTIC_FAMILIES[kind], key=lambda f: _rank(seed, kind, f)):
        broken = _semantic_inject(sample, kind, family, seed)
        if broken is None or broken == original or LINT[kind](broken):
            continue
        return RepairCase(kind, "semantic", [family], broken, copy.deepcopy(original), [])
    return None


__all__ = ["EditPair", "OPS", "RepairCase", "align_after", "candidates", "make_edit", "make_semantic_repair",
           "make_structural_repair", "remove_element", "renumber"]
