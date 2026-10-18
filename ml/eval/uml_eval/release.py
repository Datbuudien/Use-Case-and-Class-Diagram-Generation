"""Score predictions on a released test split (all four tasks: usecase, class, edit, repair).

The prompt of every record is the stored ``messages[:-1]``; the gold answer is the stored assistant content. Predictions
come as JSONL rows ``{"line": <1-based line in test.jsonl>, "output": <raw model text>, ...}``.

Per record:
- format: strict JSON (the whole output is one object), lenient JSON (an object can be cut out of extra text: counts as a
  forbidden-output case), schema valid, lint clean, exact match with the gold after canonicalisation;
- usecase/class: the generation metrics of ``score_ir`` for that diagram;
- edit/repair: *facts* — elements, members, relations and constraints written with names instead of ids, so a correct
  answer with other ids still matches. Gold changes = facts(target) Δ facts(current); predicted changes =
  facts(prediction) Δ facts(current). ``changes`` P/R/F1 compares the two; ``untouchedKept`` is the share of facts the
  gold leaves alone that the prediction also keeps.
Aggregation: rates are averaged over records; P/R/F1 are micro (summed counts).
"""

from __future__ import annotations

import json
from collections import defaultdict
from html import unescape
from pathlib import Path
from typing import Any

from .metrics import score_ir

EMPTY = {"usecase": {"actors": [], "useCases": [], "relations": [], "constraints": []},
         "class": {"classes": [], "relations": [], "constraints": []}}
_SWAP = {"fromMultiplicity": "toMultiplicity", "toMultiplicity": "fromMultiplicity"}
GENERATION_KEYS = {
    "usecase": ("actors", "useCases", "useCaseRelationsTyped", "useCaseRelationsUntyped"),
    "class": ("classes", "enums", "attributes", "attributesTyped", "methods", "classRelationsTyped",
              "classRelationsUntyped"),
}


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def parse_output(text: str) -> tuple[Any, bool]:
    """(parsed object or None, strict). Strict = the whole output is exactly one JSON object."""

    stripped = text.strip()
    try:
        value = json.loads(stripped)
        return (value, True) if isinstance(value, dict) else (None, False)
    except json.JSONDecodeError:
        pass
    start, end = stripped.find("{"), stripped.rfind("}")
    if start < 0 or end <= start:
        return None, False
    try:
        value = json.loads(stripped[start : end + 1])
        return (value, False) if isinstance(value, dict) else (None, False)
    except json.JSONDecodeError:
        return None, False


def _canonical(diagram: Any, kind: str) -> dict[str, Any] | None:
    from uml_schema.models import ClassDiagram, UseCaseDiagram

    model = UseCaseDiagram if kind == "usecase" else ClassDiagram
    try:
        return model.model_validate(diagram).model_dump(mode="json", by_alias=True, exclude_none=True)
    except Exception:  # any validation error means "not schema valid"
        return None


def _lint(diagram: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    from uml_schema import lint_class, lint_usecase

    return (lint_usecase if kind == "usecase" else lint_class)(diagram)


def _key(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def facts(diagram: Any) -> set[tuple[str, ...]]:
    """Id-free facts of one diagram (either kind); unknown shapes degrade to fewer facts, never to a crash."""

    out: set[tuple[str, ...]] = set()
    if not isinstance(diagram, dict):
        return out
    names: dict[str, str] = {}
    nodes = [n for key in ("actors", "useCases", "classes") for n in diagram.get(key) or [] if isinstance(n, dict)]
    for node in nodes:
        if "id" in node:
            names[str(node["id"])] = str(node.get("name", "?"))
    if diagram.get("system"):
        out.add(("system", _key(diagram["system"])))
    for node in nodes:
        name = str(node.get("name", "?"))
        scalars = {k: v for k, v in node.items() if k not in {"id", "attributes", "methods", "literals"}}
        out.add(("node", name, _key(scalars)))
        for attribute in node.get("attributes") or []:
            out.add(("attribute", name, _key(attribute)))
        for method in node.get("methods") or []:
            out.add(("method", name, _key(method)))
        for literal in node.get("literals") or []:
            out.add(("literal", name, str(literal)))
    for relation in diagram.get("relations") or []:
        if not isinstance(relation, dict):
            continue
        source, target = names.get(str(relation.get("from")), "?"), names.get(str(relation.get("to")), "?")
        rest = {k: v for k, v in relation.items() if k not in {"id", "from", "to"}}
        if relation.get("type") == "association" and target < source:  # undirected: B->A equals A->B, ends swapped
            source, target = target, source
            rest = {_SWAP.get(k, k): v for k, v in rest.items()}
        if "id" in relation:
            names[str(relation["id"])] = f"{relation.get('type')}:{source}->{target}"
        out.add(("relation", source, target, _key(rest)))
    for constraint in diagram.get("constraints") or []:
        if isinstance(constraint, dict):
            target = names.get(str(constraint.get("target")), "?")
            out.add(("constraint", target, str(constraint.get("category")), str(constraint.get("text"))))
    return out


def _prf(tp: int, pred: int, gold: int) -> dict[str, float | int]:
    precision = tp / pred if pred else (1.0 if not gold else 0.0)
    recall = tp / gold if gold else (1.0 if not pred else 0.0)
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"tp": tp, "predicted": pred, "gold": gold, "precision": precision, "recall": recall, "f1": f1}


def current_diagram(messages: list[dict[str, str]]) -> dict[str, Any]:
    """The diagram an edit/repair prompt starts from: the XML-escaped JSON inside <current_diagram>."""

    user = messages[-2]["content"]
    start = user.find("<current_diagram>")
    end = user.find("</current_diagram>", start + 1)
    if start < 0 or end < 0:
        raise ValueError("no <current_diagram> block in the prompt")
    return json.loads(unescape(user[start + len("<current_diagram>") : end].strip()))


def score_record(meta: dict[str, Any], record: dict[str, Any], output: str | None) -> dict[str, Any]:
    messages = record["messages"]
    gold = json.loads(messages[-1]["content"])
    kind = meta.get("diagram") or meta["task"]
    row: dict[str, Any] = {"line": meta["line"], "task": meta["task"], "diagram": kind, "language": meta["language"],
                           "testSlice": meta.get("testSlice"), "op": meta.get("op"), "mode": meta.get("mode")}
    pred, strict = parse_output(output) if output is not None else (None, False)
    row |= {"answered": output is not None, "jsonStrict": pred is not None and strict, "jsonLenient": pred is not None,
            "forbiddenOutput": pred is not None and not strict}
    canonical = _canonical(pred, kind) if pred is not None else None
    row["schemaValid"] = canonical is not None
    try:
        row["lintClean"] = canonical is not None and not _lint(pred, kind)
    except Exception:  # lint can raise on odd shapes the schema still accepted; count as not clean
        row["lintClean"] = False
    row["exact"] = canonical is not None and canonical == _canonical(gold, kind)
    if meta["task"] in GENERATION_KEYS:
        wrap = lambda d: {**EMPTY, kind: d}  # noqa: E731
        reference = score_ir(wrap(gold), wrap(gold))
        scored = score_ir(wrap(pred), wrap(gold)) if isinstance(pred, dict) else {}
        for key in GENERATION_KEYS[meta["task"]]:
            if key in scored:
                row[key] = scored[key]
            else:  # no usable prediction: every gold item is missed
                row[key] = _prf(0, 0, int(reference[key].get("gold", 0)))
    else:
        before, after = facts(current_diagram(messages)), facts(gold)
        mine = facts(pred) if pred is not None else before  # no answer = nothing changed
        gold_changes = {("+",) + f for f in after - before} | {("-",) + f for f in before - after}
        pred_changes = {("+",) + f for f in mine - before} | {("-",) + f for f in before - mine}
        row["changes"] = _prf(len(gold_changes & pred_changes), len(pred_changes), len(gold_changes))
        untouched = before & after
        row["untouchedKept"] = len(untouched & mine) / len(untouched) if untouched else 1.0
        row["facts"] = _prf(len(mine & after), len(mine), len(after))
    return row


def aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {"records": 0}
    out: dict[str, Any] = {"records": len(rows)}
    for flag in ("answered", "jsonStrict", "jsonLenient", "forbiddenOutput", "schemaValid", "lintClean", "exact"):
        out[flag] = sum(bool(r.get(flag)) for r in rows) / len(rows)
    keys = {k for r in rows for k, v in r.items() if isinstance(v, dict) and "tp" in v}
    for key in sorted(keys):
        tp = sum(r[key]["tp"] for r in rows if key in r)
        pred = sum(r[key]["predicted"] for r in rows if key in r)
        gold = sum(r[key]["gold"] for r in rows if key in r)
        out[key] = _prf(tp, pred, gold)
    kept = [r["untouchedKept"] for r in rows if "untouchedKept" in r]
    if kept:
        out["untouchedKept"] = sum(kept) / len(kept)
    return out


def score_release(release_dir: Path, predictions: Path) -> dict[str, Any]:
    test = _read_jsonl(release_dir / "test.jsonl")
    metas = [m for m in _read_jsonl(release_dir / "records.jsonl") if m["split"] == "test"]
    preds = {int(p["line"]): p for p in _read_jsonl(predictions)}
    rows = [score_record(m, test[m["line"] - 1], (preds.get(m["line"]) or {}).get("output")) for m in metas]
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[f"task={row['task']}"].append(row)
        groups[f"language={row['language']}"].append(row)
        groups[f"slice={row['testSlice']}"].append(row)
        if row["op"]:
            groups[f"edit:{row['diagram']}:{row['op']}"].append(row)
        if row["mode"]:
            groups[f"repair:{row['mode']}"].append(row)
    timing = [p["seconds"] for p in preds.values() if isinstance(p.get("seconds"), (int, float))]
    manifest = json.loads((release_dir / "manifest.json").read_text(encoding="utf-8"))
    return {
        "release": manifest.get("datasetVersion"),
        "predictions": str(predictions),
        "model": next((p.get("model") for p in preds.values() if p.get("model")), None),
        "missing": sum(1 for m in metas if m["line"] not in preds),
        "secondsPerRecord": sum(timing) / len(timing) if timing else None,
        "overall": aggregate(rows),
        "groups": {name: aggregate(group) for name, group in sorted(groups.items())},
        "records": rows,
    }


__all__ = ["current_diagram", "facts", "parse_output", "score_record", "score_release"]
