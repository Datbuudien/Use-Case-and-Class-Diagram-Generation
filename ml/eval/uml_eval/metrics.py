"""Scores for generated diagrams.

- ``score_class_view``: the SoSyM 2026 GoldenUML protocol (Calamo, Mecella, Snoeck): class F1, attribute F1 on
  (class, attribute) pairs, association F1, the 5-point multiplicity score and generalization F1. Comparable with
  the published numbers when the same matcher is used.
- ``score_ir``: PLAN 9.1 metrics on our own IR test suite: format, actor/use case/class/enum F1, attribute and
  method F1 on matched classes, typed and untyped relation F1 for both diagrams, plus the class-view scores.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .class_view import Association, ClassView, from_ir
from .matching import SemanticMatcher, match_names, normalize


@dataclass(frozen=True)
class PRF:
    tp: int
    predicted: int
    gold: int

    @property
    def precision(self) -> float:
        return self.tp / self.predicted if self.predicted else (1.0 if not self.gold else 0.0)

    @property
    def recall(self) -> float:
        return self.tp / self.gold if self.gold else (1.0 if not self.predicted else 0.0)

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0

    def as_dict(self) -> dict[str, float | int]:
        return {"tp": self.tp, "predicted": self.predicted, "gold": self.gold,
                "precision": self.precision, "recall": self.recall, "f1": self.f1}


IDENTITY_ATTRIBUTES = {"id"}


def _members(pred: set[str], gold: set[str], *, skip_identity: bool) -> tuple[int, int, int]:
    if skip_identity:
        pred = {name for name in pred if normalize(name) not in IDENTITY_ATTRIBUTES}
        gold = {name for name in gold if normalize(name) not in IDENTITY_ATTRIBUTES}
    return len(match_names(pred, gold)), len(pred), len(gold)


def _mult_points(gold: Association, pred: Association, *, swapped: bool) -> int:
    pl, pr = (pred.right_mult, pred.left_mult) if swapped else (pred.left_mult, pred.right_mult)
    points = 1
    for g, p in ((gold.left_mult, pl), (gold.right_mult, pr)):
        if g is not None and p is not None:
            points += int(g[0] == p[0]) + int(g[1] == p[1])
    return points


def score_class_view(
    pred: ClassView, gold: ClassView, *, semantic: SemanticMatcher | None = None, skip_identity: bool = True
) -> dict[str, Any]:
    """GoldenUML protocol. ``skip_identity`` ignores ``id`` attributes on both sides (gold models omit them)."""

    class_map = match_names(pred.classes, gold.classes, semantic=semantic)  # gold -> pred
    classes = PRF(len(class_map), len(pred.classes), len(gold.classes))

    tp = predicted = total = 0
    for gold_class, gold_attrs in gold.classes.items():
        pred_class = class_map.get(gold_class)
        t, _, g = _members(pred.classes.get(pred_class, set()) if pred_class else set(), gold_attrs,
                           skip_identity=skip_identity)
        tp += t
        total += g
    for pred_attrs in pred.classes.values():
        predicted += len([a for a in pred_attrs if not (skip_identity and normalize(a) in IDENTITY_ATTRIBUTES)])
    attributes = PRF(tp, predicted, total)

    used: set[int] = set()
    matched = points = 0
    for g in gold.associations:
        gl, gr = class_map.get(g.left), class_map.get(g.right)
        best, best_index = 0, None
        for index, p in enumerate(pred.associations):
            if index in used or gl is None or gr is None:
                continue
            if (p.left, p.right) == (gl, gr):
                score = _mult_points(g, p, swapped=False)
            elif (p.left, p.right) == (gr, gl):
                score = _mult_points(g, p, swapped=True)
            else:
                continue
            if score > best:
                best, best_index = score, index
        if best_index is not None:
            used.add(best_index)
            matched += 1
            points += best
    associations = PRF(matched, len(pred.associations), len(gold.associations))
    multiplicity = points / (5 * len(gold.associations)) if gold.associations else 1.0

    reverse = {p: g for g, p in class_map.items()}
    pred_inh = {(reverse.get(c, f"?{c}"), reverse.get(p, f"?{p}")) for c, p in pred.inheritance}
    inheritance = PRF(len(pred_inh & gold.inheritance), len(pred.inheritance), len(gold.inheritance))
    return {
        "classes": classes.as_dict(),
        "attributes": attributes.as_dict(),
        "associations": associations.as_dict(),
        "multiplicityScore": multiplicity,
        "inheritance": inheritance.as_dict(),
    }


def _relations(diagram: dict[str, Any], names: dict[str, str]) -> set[tuple[str, str, str]]:
    """(from, to, type) by name. A plain association has no direction, so its ends are put in a fixed order:
    `A -> B` and `B -> A` are the same association (multiplicities are not compared here)."""

    rows = set()
    for r in diagram.get("relations", []):
        # a malformed entry (e.g. a class placed in relations) is still a predicted relation that matches nothing
        ends = (names.get(r.get("from"), "?"), names.get(r.get("to"), "?"))
        if r.get("type") == "association":
            ends = tuple(sorted(ends))
        rows.add((ends[0], ends[1], r.get("type")))
    return rows


def _relation_prf(pred: set[tuple[str, str, str]], gold: set[tuple[str, str, str]], typed: bool) -> PRF:
    if typed:
        return PRF(len(pred & gold), len(pred), len(gold))
    strip = lambda rows: {frozenset((a, b)) for a, b, _ in rows}  # noqa: E731 - undirected, untyped
    p, g = strip(pred), strip(gold)
    return PRF(len(p & g), len(p), len(g))


def score_ir(pred: dict[str, Any] | None, gold: dict[str, Any], *, semantic: SemanticMatcher | None = None) -> dict[str, Any]:
    """PLAN 9.1 metrics for one generated sample (``pred`` None = invalid JSON) against its gold sample."""

    from uml_schema import lint, lint_class, lint_usecase

    if pred is None:
        return {"jsonValid": False, "lintPass": False}
    result: dict[str, Any] = {"jsonValid": True}
    uc_pred, uc_gold = pred.get("usecase") or {}, gold["usecase"]
    cl_pred, cl_gold = pred.get("class") or {}, gold["class"]
    try:
        errors = lint(pred) if "requirements" in pred else lint_usecase(uc_pred) + lint_class(cl_pred)
    except Exception:  # malformed structure is a lint failure, never a crash
        errors = [{"code": "schema"}]
    result["lintPass"] = not errors

    def names(diagram: dict[str, Any], key: str) -> list[str]:
        return [item["name"] for item in diagram.get(key, []) if isinstance(item, dict) and "name" in item]

    actor_map = match_names(names(uc_pred, "actors"), names(uc_gold, "actors"), semantic=semantic)
    usecase_map = match_names(names(uc_pred, "useCases"), names(uc_gold, "useCases"), semantic=semantic)
    result["actors"] = PRF(len(actor_map), len(names(uc_pred, "actors")), len(names(uc_gold, "actors"))).as_dict()
    result["useCases"] = PRF(len(usecase_map), len(names(uc_pred, "useCases")), len(names(uc_gold, "useCases"))).as_dict()

    def kinds(diagram: dict[str, Any], enum: bool) -> list[str]:
        return [c["name"] for c in diagram.get("classes", []) if (c.get("kind") == "enum") == enum]

    class_map = match_names(kinds(cl_pred, False), kinds(cl_gold, False), semantic=semantic)
    enum_map = match_names(kinds(cl_pred, True), kinds(cl_gold, True), semantic=semantic)
    result["classes"] = PRF(len(class_map), len(kinds(cl_pred, False)), len(kinds(cl_gold, False))).as_dict()
    result["enums"] = PRF(len(enum_map), len(kinds(cl_pred, True)), len(kinds(cl_gold, True))).as_dict()

    pred_classes = {c["name"]: c for c in cl_pred.get("classes", []) if isinstance(c, dict)}
    attr_named = attr_typed = methods = (0, 0, 0)
    for gold_class in cl_gold["classes"]:
        if gold_class.get("kind") == "enum":
            continue
        other = pred_classes.get(class_map.get(gold_class["name"], ""), {})
        g_attrs = {a["name"]: a["type"] for a in gold_class["attributes"]}
        p_attrs = {a["name"]: a["type"] for a in other.get("attributes", [])}
        hits = match_names(p_attrs, g_attrs)
        typed = sum(1 for g, p in hits.items() if g_attrs[g] == p_attrs[p])
        attr_named = tuple(x + y for x, y in zip(attr_named, (len(hits), len(p_attrs), len(g_attrs))))
        attr_typed = tuple(x + y for x, y in zip(attr_typed, (typed, len(p_attrs), len(g_attrs))))
        g_methods = {m["name"] for m in gold_class["methods"]}
        p_methods = {m["name"] for m in other.get("methods", [])}
        methods = tuple(x + y for x, y in zip(methods, (len(match_names(p_methods, g_methods)), len(p_methods), len(g_methods))))
    # predicted members of unmatched classes still count as predictions
    matched_pred = set(class_map.values())
    for name, item in pred_classes.items():
        if name not in matched_pred and item.get("kind") != "enum":
            extra_a, extra_m = len(item.get("attributes", [])), len(item.get("methods", []))
            attr_named = (attr_named[0], attr_named[1] + extra_a, attr_named[2])
            attr_typed = (attr_typed[0], attr_typed[1] + extra_a, attr_typed[2])
            methods = (methods[0], methods[1] + extra_m, methods[2])
    result["attributes"] = PRF(*attr_named).as_dict()
    result["attributesTyped"] = PRF(*attr_typed).as_dict()
    result["methods"] = PRF(*methods).as_dict()

    # relation endpoints are compared through gold names (unmatched predicted elements keep a "?" prefix)
    def renamer(pred_items: list[dict[str, Any]], mapping: dict[str, str]) -> dict[str, str]:
        back = {p: g for g, p in mapping.items()}
        return {i["id"]: back.get(i["name"], "?" + i["name"]) for i in pred_items if isinstance(i, dict) and "id" in i}

    uc_pred_names = renamer(uc_pred.get("actors", []), actor_map) | renamer(uc_pred.get("useCases", []), usecase_map)
    uc_gold_names = {i["id"]: i["name"] for i in uc_gold["actors"] + uc_gold["useCases"]}
    cl_pred_names = renamer(cl_pred.get("classes", []), class_map | enum_map)
    cl_gold_names = {i["id"]: i["name"] for i in cl_gold["classes"]}
    for label, p_diag, g_diag, p_names, g_names in (
        ("useCaseRelations", uc_pred, uc_gold, uc_pred_names, uc_gold_names),
        ("classRelations", cl_pred, cl_gold, cl_pred_names, cl_gold_names),
    ):
        p_rel, g_rel = _relations(p_diag, p_names), _relations(g_diag, g_names)
        result[label + "Typed"] = _relation_prf(p_rel, g_rel, typed=True).as_dict()
        result[label + "Untyped"] = _relation_prf(p_rel, g_rel, typed=False).as_dict()

    try:
        result["goldenUmlProtocol"] = score_class_view(from_ir(cl_pred), from_ir(cl_gold), semantic=semantic)
    except Exception:
        result["goldenUmlProtocol"] = None
    return result


def aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Micro-averaged PRF per metric (summing tp/predicted/gold) plus mean rates and mean multiplicity score."""

    out: dict[str, Any] = {"n": len(rows)}
    for key in ("jsonValid", "lintPass"):
        out[key] = sum(bool(r.get(key)) for r in rows) / len(rows) if rows else 0.0

    def micro(getter) -> dict[str, float | int] | None:
        parts = [getter(r) for r in rows]
        parts = [p for p in parts if p]
        if not parts:
            return None
        return PRF(sum(p["tp"] for p in parts), sum(p["predicted"] for p in parts), sum(p["gold"] for p in parts)).as_dict()

    keys = {k for r in rows for k, v in r.items() if isinstance(v, dict) and "tp" in v}
    for key in sorted(keys):
        out[key] = micro(lambda r, k=key: r.get(k))
    protocol = [r.get("goldenUmlProtocol") or (r if "multiplicityScore" in r else None) for r in rows]
    protocol = [p for p in protocol if p]
    if protocol:
        out["goldenUmlProtocol"] = {
            key: micro(lambda r, k=key: (r.get("goldenUmlProtocol") or r).get(k))
            for key in ("classes", "attributes", "associations", "inheritance")
        } | {"multiplicityScore": sum(p["multiplicityScore"] for p in protocol) / len(protocol)}
    return out


__all__ = ["PRF", "aggregate", "score_class_view", "score_ir"]
