"""Schema and cross-field UML/policy validation.

All public lint functions return ``{code, path, message}`` dictionaries and
never raise for invalid input. Diagram-only entry points deliberately omit
sample metadata rules such as the declared size check.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

from pydantic import ValidationError

from .models import (
    CAMEL,
    PRIMITIVES,
    UPPER,
    ClassDiagram,
    Sample,
    UseCaseDiagram,
    size_for,
)

MULT_REL = {"association", "aggregation", "composition"}
LintError = Dict[str, str]


def _loc(loc) -> str:
    out = []
    for p in loc:
        out.append(f"[{p}]" if isinstance(p, int) else ("." + str(p) if out else str(p)))
    return "".join(out)


def _schema_errors(error: Exception, prefix: str = "") -> List[LintError]:
    if isinstance(error, ValidationError):
        errors = []
        for entry in error.errors():
            suffix = _loc(entry["loc"])
            path = prefix + (("." + suffix) if prefix and suffix else suffix)
            errors.append({"code": "schema", "path": path, "message": entry["msg"]})
        return errors
    return [{"code": "schema", "path": prefix, "message": repr(error)}]


def _cycle(node, seen, parents):
    return node in seen or any(
        _cycle(parent, seen | {node}, parents)
        for parent in parents.get(node, [])
    )


def lint_usecase(diagram: dict) -> List[LintError]:
    """Validate one Use Case diagram, excluding sample-level checks."""

    try:
        UseCaseDiagram.model_validate(diagram)
    except Exception as ex:  # never crash
        return _schema_errors(ex, "usecase")

    errs: List[LintError] = []
    def E(code, path, msg): errs.append({"code": code, "path": path, "message": msg})
    def norm(n): return n.strip().lower()

    u = diagram
    ids, names = {}, {}
    for a in u["actors"]:
        p = f"usecase.actors[{a['id']}]"
        if a["id"] in ids: E("dup-id", p, "duplicate actor id")
        if norm(a["name"]) in names: E("dup-name", p, f"name clashes with {names[norm(a['name'])]}")
        ids[a["id"]] = "actor"; names[norm(a["name"])] = a["id"]
    for x in u["useCases"]:
        p = f"usecase.useCases[{x['id']}]"
        if x["id"] in ids: E("dup-id", p, "duplicate use case id")
        if norm(x["name"]) in names: E("dup-name", p, f"name clashes with {names[norm(x['name'])]}")
        ids[x["id"]] = "uc"; names[norm(x["name"])] = x["id"]
    rids, triples = set(), {}
    for r in u["relations"]:
        p = f"usecase.relations[{r['id']}]"
        if r["id"] in rids: E("dup-id", p, "duplicate relation id")
        rids.add(r["id"])
        f, t = ids.get(r["from"]), ids.get(r["to"])
        if not f or not t: E("missing-endpoint", p, f"{r['from']} -> {r['to']}"); continue
        if r["from"] == r["to"]: E("self-relation", p, "from == to")
        key = (r["type"], r["from"], r["to"])
        if key in triples: E("dup-relation", p, f"same as {triples[key]}")
        triples[key] = r["id"]
        if r["type"] == "association" and {f, t} != {"actor", "uc"}: E("assoc-endpoints", p, "association must join an actor and a use case")
        if r["type"] in ("include", "extend") and (f, t) != ("uc", "uc"): E("uc-only", p, f"{r['type']} must join two use cases")
        if r["type"] == "extend" and not (r.get("condition") or "").strip(): E("extend-condition", p, "extend requires condition")
        if r["type"] != "extend" and r.get("condition") is not None: E("condition-misuse", p, "condition only on extend")
        if r["type"] == "generalization" and f != t: E("generalization-kind", p, "generalization must join same kinds")
    # reachability from an actor
    linked = {r["to"] if ids.get(r["to"]) == "uc" else r["from"] for r in u["relations"] if r["type"] == "association"}
    changed = True
    while changed:
        changed = False
        for r in u["relations"]:
            if r["type"] in ("include", "extend"):
                for a, b in ((r["from"], r["to"]), (r["to"], r["from"])):
                    if a in linked and b not in linked: linked.add(b); changed = True
    for x in u["useCases"]:
        if x["id"] not in linked: E("orphan-usecase", f"usecase.useCases[{x['id']}]", "not reachable from any actor")
    # generalization cycles
    gpar = {}
    for r in u["relations"]:
        if r["type"] == "generalization": gpar.setdefault(r["from"], []).append(r["to"])
    for n in gpar:
        if _cycle(n, set(), gpar): E("cycle", "usecase.relations", f"generalization cycle at {n}")
    kids = set()
    for k in u["constraints"]:
        p = f"usecase.constraints[{k['id']}]"
        if k["id"] in kids: E("dup-id", p, "duplicate constraint id")
        kids.add(k["id"])
        if k["target"] not in ids and k["target"] not in rids: E("missing-target", p, k["target"])
    return errs


def lint_class(diagram: dict) -> List[LintError]:
    """Validate one Class diagram, excluding sample-level checks."""

    try:
        ClassDiagram.model_validate(diagram)
    except Exception as ex:  # never crash
        return _schema_errors(ex, "class")

    errs: List[LintError] = []
    def E(code, path, msg): errs.append({"code": code, "path": path, "message": msg})
    def norm(n): return n.strip().lower()

    c = diagram
    cids, cnames = {}, {}
    for k in c["classes"]:
        p = f"class.classes[{k['id']}]"
        if k["id"] in cids: E("dup-id", p, "duplicate class id")
        if norm(k["name"]) in cnames: E("dup-name", p, f"name clashes with {cnames[norm(k['name'])]}")
        cids[k["id"]] = k; cnames[norm(k["name"])] = k["id"]
    class_names = {k["name"] for k in c["classes"]}
    enum_ids = {k["name"]: k["id"] for k in c["classes"] if k["kind"] == "enum"}
    def type_known(t):
        inner = t[5:-1] if t.startswith("List<") else t
        return inner in PRIMITIVES or inner in class_names
    for k in c["classes"]:
        p = f"class.classes[{k['id']}]"
        if k["kind"] == "enum":
            if k["attributes"] or k["methods"] or not k.get("literals"): E("enum-shape", p, "enum has only literals (at least one)")
            if k["isAbstract"]: E("enum-abstract", p, "enum cannot be abstract")
            lits = k.get("literals") or []
            if len(set(lits)) != len(lits): E("dup-literal", p, "duplicate literal")
            for l in lits:
                if not UPPER.match(l): E("naming", f"{p}.literals[{l}]", "literal must be UPPER_SNAKE_CASE")
        else:
            if k.get("literals") is not None: E("literals-misuse", p, "literals only on enum")
        if k["kind"] == "interface" and (k["attributes"] or not k["isAbstract"]): E("interface-shape", p, "interface: no attributes, isAbstract=true")
        derivations = [q["text"] for q in c["constraints"] if q["category"] == "derivation" and q["target"] == k["id"]]
        seen = set()
        for a in k["attributes"]:
            ap = f"{p}.attributes[{a['name']}]"
            if a["name"] in seen: E("dup-member", ap, "duplicate attribute")
            seen.add(a["name"])
            if not type_known(a["type"]): E("unknown-type", ap, f"type {a['type']} is not a primitive or a class in this diagram")
            if a.get("isStatic"):
                if not UPPER.match(a["name"]): E("naming", ap, "static attribute must be UPPER_SNAKE_CASE")
                if a.get("defaultValue") is None: E("static-default", ap, "static attribute needs defaultValue")
            else:
                if not CAMEL.match(a["name"]): E("naming", ap, "attribute must be camelCase")
                if a.get("defaultValue") is not None: E("default-misuse", ap, "defaultValue only on static attributes")
            if a.get("isDerived"):
                if not any(re.search(rf"\b{re.escape(a['name'])}\b", d) for d in derivations):
                    E("derived-undefined", ap, "isDerived attribute needs a derivation constraint on its class that names it")
            if a["type"] in enum_ids:
                if not any(r["type"] == "dependency" and r["from"] == k["id"] and r["to"] == enum_ids[a["type"]] for r in c["relations"]):
                    E("enum-dependency", ap, f"enum attribute needs dependency {k['id']} -> {enum_ids[a['type']]}")
        sigs = set()
        for m in k["methods"]:
            mp = f"{p}.methods[{m['name']}]"
            if m["returnType"] != "void" and not type_known(m["returnType"]): E("unknown-type", mp, f"returnType {m['returnType']}")
            pn = set()
            for q in m["params"]:
                if q["name"] in pn: E("dup-member", mp, f"duplicate param {q['name']}")
                pn.add(q["name"])
                if not type_known(q["type"]): E("unknown-type", mp, f"param {q['name']}: {q['type']}")
            sig = (m["name"], tuple(q["type"] for q in m["params"]))
            if sig in sigs: E("dup-member", mp, "duplicate method signature")
            sigs.add(sig)
    rids, pairs = set(), {}
    for r in c["relations"]:
        p = f"class.relations[{r['id']}]"
        if r["id"] in rids: E("dup-id", p, "duplicate relation id")
        rids.add(r["id"])
        if r["from"] not in cids or r["to"] not in cids: E("missing-endpoint", p, f"{r['from']} -> {r['to']}"); continue
        src, dst = cids[r["from"]], cids[r["to"]]
        if r["from"] == r["to"]: E("self-relation", p, "from == to")
        has_m = r.get("fromMultiplicity") is not None or r.get("toMultiplicity") is not None
        if r["type"] in MULT_REL:
            if r.get("fromMultiplicity") is None or r.get("toMultiplicity") is None: E("multiplicity-required", p, "both ends need multiplicity")
            if r["type"] == "composition" and r.get("fromMultiplicity") not in ("1", "0..1"): E("composition-whole", p, "whole side must be 1 or 0..1")
            if "enum" in (src["kind"], dst["kind"]): E("enum-relation", p, f"enum cannot take part in {r['type']}")
        elif has_m: E("multiplicity-forbidden", p, f"{r['type']} must not have multiplicity")
        if r["type"] == "realization":
            if dst["kind"] != "interface": E("realization-target", p, "target must be an interface")
            if src["kind"] != "class": E("realization-source", p, "source must be a class")
        if r["type"] == "inheritance" and (src["kind"] != dst["kind"] or src["kind"] == "enum"): E("inheritance-kind", p, "class->class or interface->interface only")
        if r["type"] == "dependency" and dst["kind"] == "enum" and dst["name"] not in {a["type"] for a in src["attributes"]}:
            E("enum-dependency", p, "dependency to an enum must be backed by an attribute of that type")
        pairs.setdefault((r["from"], r["to"], r["type"]), []).append(r.get("label"))
    for (f, t, ty), labels in pairs.items():
        if len(labels) > 1 and (None in labels or len(set(labels)) != len(labels)):
            E("multi-edge-label", "class.relations", f"multiple {ty} edges {f}->{t} need distinct labels")
    ipar = {}
    for r in c["relations"]:
        if r["type"] == "inheritance": ipar.setdefault(r["from"], []).append(r["to"])
    for n in ipar:
        if _cycle(n, set(), ipar): E("cycle", "class.relations", f"inheritance cycle at {n}")
    kids = set()
    for k in c["constraints"]:
        p = f"class.constraints[{k['id']}]"
        if k["id"] in kids: E("dup-id", p, "duplicate constraint id")
        kids.add(k["id"])
        if k["target"] not in cids and k["target"] not in rids: E("missing-target", p, k["target"])
    return errs


def lint(s: Dict[str, Any]) -> List[LintError]:
    """Validate a complete sample, preserving the historical output contract."""

    try:
        Sample.model_validate(s)
    except Exception as ex:  # never crash
        return _schema_errors(ex)

    errs: List[LintError] = []
    class_count = len(s["class"]["classes"])
    expected_size = size_for(class_count)
    if s["size"] != expected_size:
        errs.append(
            {
                "code": "size-mismatch",
                "path": "size",
                "message": f"size must be {expected_size} for {class_count} classes",
            }
        )
    errs.extend(lint_usecase(s["usecase"]))
    errs.extend(lint_class(s["class"]))
    return errs
