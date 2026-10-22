"""Classification of one product job (a validated export line) on independent axes.

Every axis gives each processed job exactly one value, so each axis's counts add up to the processed jobs:

- `category`: what kind of failure the job is, or `ok`. A failed job by its error code (`no-change`, an edit given
  back unchanged, is a `changeset-mismatch`); a succeeded job by the first
  issue in this order: `fallback` (another model answered), `changeset-mismatch` (what was written disagrees with the
  diagram or the instruction), `semantic` (valid but far from gold), `lint` (applied with residual lint warnings).
- `phase`: where the outcome was decided: `generate` / `edit` (first answer), `repair` (a repair round), `apply`
  (after the model: the write was refused), `pre-model` (no model call).
- `crud`: what the change set applied: create / update / delete / mixed / none.
- `requestedCrud`: what was asked: a generate creates; an edit by its gold record's op, the mock marker, or the verbs of
  its instruction; `unknown` when none of them says.
- `lintCode`: the lint code behind a `lint` job (the most frequent final error or warning), else `none`.
- `origin`: who answered — `model`, the end-to-end `mock` LLM, a unit-test `test-double`, or the `stub` pipeline.
- `goldMatch`: `hash` / `text` (requirements of a gold sample), `instruction` (an edit instruction of the release), or
  `none`.

`tags` are not exclusive (a job can be repaired, cached and fallback at once); they never add up to anything.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any

from .product_gold import GoldIndex, below_floor, score_generation

RULES_VERSION = 2  # 2: failed `no-change` edits are changeset-mismatch

CATEGORIES = (
    "ok", "schema", "lint", "semantic", "timeout", "fallback", "changeset-mismatch", "model-error", "platform",
    "cancelled", "unknown",
)
PHASES = ("generate", "edit", "repair", "apply", "pre-model")
CRUD = ("create", "update", "delete", "mixed", "none")
REQUESTED_CRUD = ("create", "update", "delete", "mixed", "unknown")
ORIGINS = ("model", "mock", "test-double", "stub")
GOLD_MATCHES = ("hash", "text", "instruction", "none")

# Job error codes of the AI service (app.domain.job.ErrorCode).
TIMEOUT_CODES = frozenset({"model-timeout", "job-timeout"})
SCHEMA_CODES = frozenset({"invalid-output", "too-large"})
LINT_CODES = frozenset({"lint-unrecoverable"})
MODEL_ERROR_CODES = frozenset({"model-error"})
# An edit the model gave back unchanged: its change set misses the instruction (nothing was written).
NO_CHANGE_CODES = frozenset({"no-change"})
PLATFORM_CODES = frozenset({
    "quota-exceeded", "collab-unavailable", "apply-failed", "document-changed", "diagram-not-found",
    "wrong-diagram-type", "interrupted", "internal",
})
# Raised after the model answered: the collaboration service refused the write, or the diagram moved underneath.
APPLY_CODES = frozenset({"apply-failed", "document-changed"})

# The end-to-end mock LLM (infra/mock-llm/server.py, infra/docker-compose.e2e.yml) answers from this sample, adds
# these names on an edit, and is steered by `[mock:...]` markers.
MOCK_SAMPLE = "sample_011"
MOCK_NAMES = frozenset({"Mock Reviewer", "Mock Auditor", "MockNote", "MockAudit"})
_MOCK_MARKER = re.compile(r"\[mock:([a-z]+)\]")
_MOCK_OPS = {"rename": {"update"}, "delete": {"delete"}, "mixed": {"create", "update", "delete"}}

# Instruction verbs, English and Vietnamese. Lenient on purpose: a mismatch needs none of the requested ops applied.
_VERBS = {
    "create": re.compile(r"\b(add|adds|create|introduce|insert|thêm|tạo|bổ sung)\b", re.IGNORECASE),
    "update": re.compile(r"\b(rename|change|update|modify|replace|move|đổi|sửa|cập nhật|chuyển|thay)\b", re.IGNORECASE),
    "delete": re.compile(r"\b(remove|delete|drop|xoá|xóa|bỏ|gỡ)\b", re.IGNORECASE),
}
_OP_OF_CHANGE = {"added": "create", "updated": "update", "deleted": "delete"}
_ELEMENT_KINDS = frozenset({"actor", "usecase", "class", "interface", "enum"})
_COLLECTION = {"actor": "actors", "usecase": "useCases", "class": "classes", "interface": "classes",
               "enum": "classes", "relation": "relations", "constraint": "constraints"}
_MEMBER_REF = re.compile(r"^(?P<owner>[^.]+)\.(?P<collection>attributes|methods|literals)\[(?P<identity>.*)\]$")


def attempt_phase(attempt: dict[str, Any]) -> str:
    if attempt["attempt"] > 0:
        return "repair"
    return "edit" if attempt["step"] == "edit" else "generate"


def classify(record: dict[str, Any], gold: GoldIndex, mock_sample: dict[str, Any] | None) -> dict[str, Any]:
    """The `origin`, `gold` and `classification` blocks of one normalised row."""

    origin, evidence = _origin(record, mock_sample)
    gold_block, requested_gold = _gold(record, gold)
    requested = _requested(record, requested_gold)
    applied = _applied(record["changeSet"], task=record["task"])
    issues = _changeset_issues(record, requested) if record["status"] == "succeeded" else []
    tags = _tags(record, issues, requested, applied, gold_block)
    category, lint_code = _category(record, issues, gold_block)
    classification = {
        "category": category,
        "phase": _phase(record),
        "crud": _crud(applied),
        "requestedCrud": _crud(requested) if requested else "unknown",
        "lintCode": lint_code,
        "changeSetIssues": issues,
        "tags": tags,
    }
    return {"origin": origin, "originEvidence": evidence, "gold": gold_block, "classification": classification}


# --- origin -------------------------------------------------------------------------------------------------------

def _origin(record: dict[str, Any], mock_sample: dict[str, Any] | None) -> tuple[str, list[str]]:
    models = [str(model) for model in record["modelsActual"]]
    if "stub" in models:
        return "stub", ["model:stub"]
    if any(model.startswith("fake/") for model in models):
        return "test-double", ["model:fake"]
    evidence = []
    if _MOCK_MARKER.search(record["prompt"]):
        evidence.append("prompt:mock-marker")
    names = {entry.get("name") for entry in record["changeSet"] or [] if isinstance(entry, dict)}
    if names & MOCK_NAMES:
        evidence.append("changeset:mock-names")
    if mock_sample is not None and record["task"] == "generate" and _is_mock_generation(record, mock_sample):
        evidence.append(f"output:{MOCK_SAMPLE}")
    return ("mock", evidence) if evidence else ("model", [])


def _is_mock_generation(record: dict[str, Any], sample: dict[str, Any]) -> bool:
    """The job wrote exactly the mock's sample: by its final IR when exported, else by the names its change set added
    (jobs exported before the final IR was stored)."""

    if record["finalIr"]:
        written = {item["type"]: item["ir"] for item in record["finalIr"]}
        return bool(written) and all(_stable(ir) == _stable(sample.get(kind)) for kind, ir in written.items())
    added: dict[str, set[str]] = {}
    for entry in record["changeSet"] or []:
        if entry.get("op") == "added" and entry.get("kind") in _ELEMENT_KINDS:
            added.setdefault(entry.get("diagram", ""), set()).add(entry.get("name", ""))
    if not added:
        return False
    expected = {
        "usecase": {item["name"] for item in sample["usecase"]["actors"] + sample["usecase"]["useCases"]},
        "class": {item["name"] for item in sample["class"]["classes"]},
    }
    return all(names == expected.get(kind) for kind, names in added.items())


def _stable(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


# --- gold ---------------------------------------------------------------------------------------------------------

def _gold(record: dict[str, Any], gold: GoldIndex) -> tuple[dict[str, Any], set[str]]:
    if record["task"] == "generate":
        masked_any = any(record["pii"]["masked"].values())
        level, matches = gold.match_generate(record["prompt"], record["promptHash"], masked_any)
        block: dict[str, Any] = {
            "match": level,
            "ids": [f"{m.source}:{m.id}" for m in matches],
            "splits": sorted({m.split for m in matches}),
            "scores": None,
            "belowFloor": [],
        }
        if matches and record["finalIr"]:
            scores = score_generation(record["finalIr"], matches[0])
            block["scores"] = scores or None
            block["belowFloor"] = below_floor(scores)
        return block, set()
    edits = gold.match_edit(record["prompt"])
    block = {
        "match": "instruction" if edits else "none",
        "ids": [f"release:{e.record_id}" for e in edits],
        "splits": sorted({e.split for e in edits}),
        "scores": None,
        "belowFloor": [],
    }
    return block, {e.op for e in edits if e.op in ("create", "update", "delete")}


# --- crud ---------------------------------------------------------------------------------------------------------

def _requested(record: dict[str, Any], from_gold: set[str]) -> set[str]:
    if record["task"] == "generate":
        return {"create"}
    if from_gold:
        return from_gold
    marker = _MOCK_MARKER.search(record["prompt"])
    if marker and marker.group(1) in _MOCK_OPS:
        return set(_MOCK_OPS[marker.group(1)])
    return {op for op, verbs in _VERBS.items() if verbs.search(record["prompt"])}


def _applied(change_set: list[dict[str, Any]] | None, *, task: str = "edit") -> set[str]:
    # A generate into a fresh tab replaces the placeholder system name: an update of the system box that nobody asked
    # for and that tells nothing about the generation. An edit's system rename is a real update.
    return {
        _OP_OF_CHANGE[entry["op"]]
        for entry in change_set or []
        if entry.get("op") in _OP_OF_CHANGE and not (task == "generate" and entry.get("kind") == "system")
    }


def _crud(ops: set[str]) -> str:
    if not ops:
        return "none"
    return next(iter(ops)) if len(ops) == 1 else "mixed"


# --- change set -----------------------------------------------------------------------------------------------------

def _changeset_issues(record: dict[str, Any], requested: set[str]) -> list[str]:
    change_set = record["changeSet"]
    if change_set is None:
        return ["changeset-missing"]
    issues: set[str] = set()
    if record["task"] == "edit" and not change_set:
        issues.add("changeset-empty")
    if record["finalIr"]:
        issues |= _against_final_ir(change_set, record["finalIr"])
    if record["task"] == "edit" and requested and change_set:
        applied = _applied(change_set)
        if not applied & requested:
            issues.add("changeset-op-mismatch")
        # Anything removed — element, relation, constraint or member — when nobody asked for a removal is work lost.
        if "delete" not in requested and any(entry.get("op") == "deleted" for entry in change_set):
            issues.add("changeset-unrequested-delete")
    return sorted(issues)


def _against_final_ir(change_set: list[dict[str, Any]], final_ir: list[dict[str, Any]]) -> set[str]:
    """Every added or updated entry is something the written diagram has; a deleted element is gone.

    Compared by name, never by `ref`: the change set's ids come from the collaboration service's export after the
    write, which numbers elements in document order, while `finalIr` keeps the ids of the IR that was sent."""

    by_id = {item.get("diagramId"): item for item in final_ir}
    by_type = {item.get("type"): item for item in final_ir}
    issues: set[str] = set()
    added_names = {(e.get("diagram"), e.get("kind"), str(e.get("name", "")).casefold())
                   for e in change_set if e.get("op") == "added"}
    for entry in change_set:
        written = by_id.get(entry.get("diagramId")) or by_type.get(entry.get("diagram"))
        if written is None:
            issues.add("changeset-not-in-ir")
            continue
        ir = written["ir"]
        kind, op = entry.get("kind"), entry.get("op")
        name = str(entry.get("name", ""))
        if op in ("added", "updated"):
            if not _has(ir, kind, name, str(entry.get("ref", ""))):
                issues.add("changeset-not-in-ir")
        elif (
            op == "deleted"
            and kind in _ELEMENT_KINDS
            and _has(ir, kind, name, "")
            and (entry.get("diagram"), kind, name.casefold()) not in added_names
        ):
            issues.add("changeset-deleted-still-present")
    return issues


def _has(ir: dict[str, Any], kind: str | None, name: str, ref: str) -> bool:
    """Whether `ir` holds an element (or member) of this kind under this name."""

    if kind == "system":
        system = ir.get("system")
        return isinstance(system, dict) and system.get("name") == name
    if kind in ("attribute", "method", "literal"):
        member = _MEMBER_REF.match(ref)
        identity = member["identity"] if member else name
        for owner in ir.get("classes", []):
            if kind == "attribute" and any(a.get("name") == identity for a in owner.get("attributes", [])):
                return True
            if kind == "literal" and identity in (owner.get("literals") or []):
                return True
            if kind == "method" and any(_signature(m) == identity for m in owner.get("methods", [])):
                return True
        return False
    collection = _COLLECTION.get(kind or "")
    if collection is None:
        return False
    items = [i for i in ir.get(collection, []) if isinstance(i, dict)]
    if kind == "relation":
        return any(i.get("type") == name for i in items)
    if kind == "constraint":
        return any(i.get("text") == name for i in items)
    folded = name.casefold()
    return any(
        str(i.get("name", "")).casefold() == folded
        and (kind not in ("class", "interface", "enum") or i.get("kind") == kind)
        for i in items
    )


def _signature(method: dict[str, Any]) -> str:
    return f"{method.get('name')}({','.join(p.get('type', '') for p in method.get('params', []))})"


# --- category, phase, tags ------------------------------------------------------------------------------------------

def _final_codes(record: dict[str, Any]) -> list[str]:
    errors = (record["error"] or {}).get("lintErrors") or []
    if record["status"] == "succeeded":
        errors = record["warnings"] or []
    if not isinstance(errors, list):
        return []
    return [str(e.get("code")) for e in errors if isinstance(e, dict) and e.get("code")]


def _primary_lint_code(codes: list[str]) -> str:
    lint_only = [code for code in codes if code != "schema" and not code.startswith("output.")]
    if not lint_only:
        return "none"
    counts = Counter(lint_only)
    return min(counts, key=lambda code: (-counts[code], code))


def _is_schema(codes: list[str]) -> bool:
    return bool(codes) and all(code == "schema" or code.startswith("output.") for code in codes)


def _category(record: dict[str, Any], issues: list[str], gold_block: dict[str, Any]) -> tuple[str, str]:
    status, code = record["status"], record["errorCode"]
    if status == "cancelled":
        return "cancelled", "none"
    if status == "failed":
        if code in TIMEOUT_CODES:
            return "timeout", "none"
        if code in SCHEMA_CODES:
            return "schema", "none"
        if code in LINT_CODES:
            codes = _final_codes(record)
            return ("schema", "none") if _is_schema(codes) else ("lint", _primary_lint_code(codes))
        if code in MODEL_ERROR_CODES:
            return "model-error", "none"
        if code in NO_CHANGE_CODES:
            return "changeset-mismatch", "none"
        if code in PLATFORM_CODES:
            return "platform", "none"
        return "unknown", "none"
    if record["totals"]["fallbackUsed"] or any(a["fallback"] for a in record["attempts"]):
        return "fallback", "none"
    if issues:
        return "changeset-mismatch", "none"
    if gold_block["belowFloor"]:
        return "semantic", "none"
    codes = _final_codes(record)
    if codes:
        return "lint", _primary_lint_code(codes)
    return "ok", "none"


def _phase(record: dict[str, Any]) -> str:
    attempts = record["attempts"]
    if record["status"] == "succeeded":
        return "repair" if any(a["attempt"] > 0 for a in attempts) else record["task"]
    if record["errorCode"] in APPLY_CODES:
        return "apply"
    if not attempts:
        return "pre-model"
    return attempt_phase(max(attempts, key=lambda a: a["seq"]))


def _tags(
    record: dict[str, Any], issues: list[str], requested: set[str], applied: set[str], gold_block: dict[str, Any]
) -> list[str]:
    attempts = record["attempts"]
    tags: set[str] = set()
    if record["totals"]["fallbackUsed"] or any(a["fallback"] for a in attempts):
        tags.add("fallback")
    if any(a["attempt"] > 0 for a in attempts):
        tags.add("repaired" if record["status"] == "succeeded" else "repair-attempted")
    if any(a["outcome"] == "rejected" for a in attempts):
        tags.add("rejected-output")
    if attempts and all(a["cacheHit"] for a in attempts):
        tags.add("cached")
    if any(a["outcome"] is None for a in attempts):
        tags.add("legacy-steps")  # rows written before steps recorded an outcome
    if record["warnings"]:
        tags.add("warnings")
    if record["status"] == "succeeded" and not record["finalIr"]:
        tags.add("no-final-ir")  # exported before the service stored the applied IR
    if gold_block["belowFloor"]:
        tags.add("semantic-below-floor")
    if record["task"] == "edit" and requested - applied and applied & requested:
        tags.add("changeset-partial")
    if record["task"] == "edit" and requested and "update" not in requested and "update" in applied:
        tags.add("changeset-unrequested-update")  # a side change, not counted as a mismatch
    tags.update(issues)
    return sorted(tags)
