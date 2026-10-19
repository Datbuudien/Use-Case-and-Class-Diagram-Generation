"""The v3 decision (W8, part 2): does the fine-tuned model need targeted data and another fine-tune?

    py -m uml_eval decide-v3 --import product/imports/<importId> --out reports/w8-v3-decision.json [--check]

Input is one frozen product import (uml_eval.product_import), read as it is: the decision regenerates from the
normalised export, never from the service or its database. Only real-model jobs (`origin: model`) count; mock, test
double and stub jobs exercise the platform, not the model.

Units
- job: one real-model job.
- step: one diagram a job asked the model for — (job, `usecase` | `class` | `edit`). A step is answered when one of its
  calls returned text; a step whose first call failed (model error, timeout) is unanswered and left out of the lint
  rates. A class step after a failed use case step never exists.
- first answer (before repair): the step's first answer, attempt 0. Last answer (after repair): its last answer.

Lint pass is the frozen W3 metric (`release.score_record`, `lintClean`): the answer, as the model wrote it, is one JSON
object, valid against the schema and clean under uml_schema lint. The service records lint after its deterministic
fixes (`fixes`), and each fix only fires on a fault, so FIX_IMPLIES maps a fix back to the lint code of the raw answer.
A fix kind with no mapping stops the decision: it must be mapped before it can be counted. A rejected answer (prose,
fence, broken JSON) and a too-large one never pass. The service's own view (after fixes) is reported beside it.

Fallback rate: jobs with a call answered by the fallback model / real-model jobs. A failed call cannot show whether a
fallback was tried, so jobs with one give an upper bound.

Gate (W8 plan): v3 is required when the fallback rate is above 10 % or lint pass before repair is below 85 %. Rates are
compared as exact fractions, so the outcome is a function of the import alone.

Generation jobs that match gold and stored their final IR are scored with the W3 generation metrics (`score_ir`, the
release suite's keys and wrapping). Edits are not scored against gold (the product edits the user's diagram, not a
record's); their checks are the change set against the instruction, from the import's classification.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

from .metrics import PRF, score_ir
from .product_gold import GoldIndex
from .release import EMPTY, GENERATION_KEYS

DECISION_VERSION = 1
FALLBACK_RATE_MAX = Fraction(10, 100)  # v3 when the fallback rate is above this
LINT_PASS_BEFORE_REPAIR_MIN = Fraction(85, 100)  # v3 when lint pass before repair is below this
STEP_KINDS = ("usecase", "class", "edit")
NO_ANSWER = frozenset({"error", "timeout"})
NOT_PARSED = frozenset({"rejected"})

# A service fix -> the lint code its trigger is (services/ai app/pipeline/autofix.py). Keyed by the first two, then the
# first `:`-separated part of the fix string.
FIX_IMPLIES = {
    "cascade:relation": "missing-endpoint",  # the answer kept a relation to an element it deleted
    "cascade:constraint": "missing-target",  # ... or a constraint on one
    "enum-dependency:remove": "enum-dependency",  # a dependency to an enum no attribute uses
    "enum-dependency:add": "enum-dependency",  # an enum-typed attribute without its dependency
    "id": "schema",  # a malformed relation/constraint id; W3 validates the raw answer without normalising ids
}


class DecisionInputError(RuntimeError):
    """The import cannot support a decision: inconsistent, unknown content, or no real-model evidence."""


# --- steps ----------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Answer:
    seq: int
    attempt: int
    outcome: str
    service_codes: tuple[str, ...]  # what the service recorded: lint after fixes, or the output.* rejection code
    raw_codes: tuple[str, ...]  # what the answer as written had: service codes + the faults the fixes imply

    @property
    def raw_clean(self) -> bool:
        return not self.raw_codes

    @property
    def service_clean(self) -> bool:
        return not self.service_codes


@dataclass(frozen=True)
class Step:
    job: dict[str, Any]
    kind: str
    answers: tuple[Answer, ...]
    failed_calls: int

    @property
    def answered(self) -> bool:
        return bool(self.answers)

    @property
    def first(self) -> Answer:
        return self.answers[0]

    @property
    def last(self) -> Answer:
        return self.answers[-1]

    @property
    def rounds(self) -> int:
        return max(a.attempt for a in self.answers)


def implied_code(fix: str) -> str:
    parts = fix.split(":")
    for key in (":".join(parts[:2]), parts[0]):
        if key in FIX_IMPLIES:
            return FIX_IMPLIES[key]
    raise DecisionInputError(f"fix {fix!r} has no lint code in FIX_IMPLIES; map it before deciding")


def _answer(attempt: dict[str, Any]) -> Answer:
    service = list(attempt["lintCodes"])
    if attempt["outcome"] == "too-large":
        service.append("too-large")  # refused before lint ran
    if attempt["outcome"] in NOT_PARSED and not service:
        service.append("output.rejected")
    raw = service + [implied_code(fix) for fix in attempt["fixes"]]
    return Answer(attempt["seq"], attempt["attempt"], attempt["outcome"], tuple(sorted(set(service))),
                  tuple(sorted(set(raw))))


def steps_of(job: dict[str, Any]) -> list[Step]:
    by_kind: dict[str, list[dict[str, Any]]] = {}
    for attempt in sorted(job["attempts"], key=lambda a: a["seq"]):
        if attempt["step"] not in STEP_KINDS:
            raise DecisionInputError(f"export line {job['exportLine']}: unknown step {attempt['step']!r}")
        if attempt["outcome"] is None:
            raise DecisionInputError(f"export line {job['exportLine']}: a real-model call without an outcome")
        by_kind.setdefault(attempt["step"], []).append(attempt)
    return [
        Step(job, kind, tuple(_answer(a) for a in attempts if a["outcome"] not in NO_ANSWER),
             sum(1 for a in attempts if a["outcome"] in NO_ANSWER))
        for kind, attempts in by_kind.items()
    ]


# --- numbers --------------------------------------------------------------------------------------------------------

def rate(numerator: int, denominator: int) -> dict[str, Any]:
    """A share with its counts, rounded value and Wilson 95 % interval (None when nothing was counted)."""

    if not denominator:
        return {"numerator": numerator, "denominator": 0, "rate": None, "wilson95": None}
    p, n, z = numerator / denominator, denominator, 1.959963984540054
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return {"numerator": numerator, "denominator": denominator, "rate": round(p, 4),
            "wilson95": [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]}


def _below(share: dict[str, Any], threshold: Fraction) -> bool | None:
    return Fraction(share["numerator"], share["denominator"]) < threshold if share["denominator"] else None


def _rounded(prf: PRF) -> dict[str, Any]:
    return {k: round(v, 4) if isinstance(v, float) else v for k, v in prf.as_dict().items()}


def _lint_rates(steps: list[Step], *, clean: str, which: str, skip_unparsed: bool = False) -> dict[str, Any]:
    def passed(step: Step) -> bool:
        return getattr(getattr(step, which), clean)

    pool = [s for s in steps if not (skip_unparsed and s.first.outcome in NOT_PARSED)]
    out = {"all": rate(sum(passed(s) for s in pool), len(pool))}
    for kind in STEP_KINDS:
        own = [s for s in pool if s.kind == kind]
        out[kind] = rate(sum(passed(s) for s in own), len(own))
    return out


# --- sections -------------------------------------------------------------------------------------------------------

def _fallback(jobs: list[dict[str, Any]]) -> dict[str, Any]:
    calls = [a for job in jobs for a in job["attempts"]]
    answered = [a for a in calls if a["outcome"] not in NO_ANSWER]
    with_fallback = [j for j in jobs if j["totals"]["fallbackUsed"] or any(a["fallback"] for a in j["attempts"])]
    unknown = [j for j in jobs if j not in with_fallback and any(a["outcome"] in NO_ANSWER for a in j["attempts"])]
    return {
        "jobs": rate(len(with_fallback), len(jobs)),
        "answeredCalls": rate(sum(1 for a in answered if a["fallback"]), len(answered)),
        "failedCalls": len(calls) - len(answered),
        "jobsUpperBound": rate(len(with_fallback) + len(unknown), len(jobs)),
        "modelsActual": dict(sorted(Counter(a["modelActual"] for a in answered).items())),
    }


def _repair(steps: list[Step]) -> dict[str, Any]:
    entering = [s for s in steps if s.first.outcome == "repair"]
    recovered = [s for s in entering if s.last.outcome == "accepted"]
    warned = [s for s in entering if s.last.outcome == "accepted-with-warnings"]
    unrecovered = [s for s in entering if s.last.outcome not in ("accepted", "accepted-with-warnings")]
    rejected_first = [s for s in steps if s.first.outcome in NOT_PARSED]
    return {
        "stepsEnteringRepair": rate(len(entering), len(steps)),
        "recovered": rate(len(recovered), len(entering)),
        "acceptedWithWarnings": rate(len(warned), len(entering)),
        "unrecovered": rate(len(unrecovered), len(entering)),
        "roundsUsed": {str(k): v for k, v in sorted(Counter(s.rounds for s in entering).items())},
        "unrecoveredSameCodesEveryRound": sum(1 for s in unrecovered if len({a.service_codes for a in s.answers}) == 1),
        "codesAtEntry": dict(sorted(Counter(c for s in entering for c in s.first.service_codes).items())),
        "formatRejectedFirstAnswers": rate(len(rejected_first), len(steps)),
        "formatRecoveredByRetry": rate(
            sum(1 for s in rejected_first if len(s.answers) > 1 and s.answers[1].outcome not in NOT_PARSED),
            len(rejected_first),
        ),
    }


def _edits(jobs: list[dict[str, Any]], steps: list[Step]) -> dict[str, Any]:
    edits = [j for j in jobs if j["task"] == "edit"]
    done = [j for j in edits if j["status"] == "succeeded"]

    def tagged(tag: str) -> int:
        return sum(1 for j in done if tag in j["classification"]["tags"])

    edit_steps = [s for s in steps if s.kind == "edit" and s.answered]
    dangling = sum(1 for s in edit_steps if {"missing-endpoint", "missing-target"} & set(s.first.raw_codes))
    return {
        "jobs": len(edits),
        "succeeded": len(done),
        "distinctInstructions": len({j["promptHash"] for j in edits}),
        "goldMatched": sum(1 for j in edits if j["gold"]["match"] != "none"),
        "requestedOpApplied": rate(len(done) - tagged("changeset-op-mismatch"), len(done)),
        "unrequestedDelete": rate(tagged("changeset-unrequested-delete"), len(done)),
        "partial": rate(tagged("changeset-partial"), len(done)),
        "unrequestedUpdate": rate(tagged("changeset-unrequested-update"), len(done)),
        "danglingReferenceInAnswer": rate(dangling, len(edit_steps)),
        "ok": rate(sum(1 for j in done if j["classification"]["category"] == "ok"), len(done)),
    }


def _wrapped(kind: str, diagram: dict[str, Any]) -> dict[str, Any]:
    """One diagram as the release suite scores it: the other kind empty on both sides."""

    return {**EMPTY, kind: diagram}


def _generation(jobs: list[dict[str, Any]], gold: GoldIndex | None) -> dict[str, Any]:
    generate = [j for j in jobs if j["task"] == "generate"]
    matched = [j for j in generate if j["gold"]["match"] in ("hash", "text")]
    scorable = [j for j in matched if j["finalIr"]]
    out: dict[str, Any] = {
        "jobs": len(generate),
        "goldMatched": len(matched),
        "withFinalIr": sum(1 for j in generate if j["finalIr"]),
        "scored": len(scorable),
        "distinctPrompts": len({j["promptHash"] for j in generate}),
        "metrics": {kind: None for kind in ("usecase", "class")},
    }
    if not scorable:
        return out
    if gold is None:
        raise DecisionInputError(f"{len(scorable)} generation jobs can be scored against gold, but no gold was given")
    sums: dict[str, dict[str, list[int]]] = {kind: {} for kind in GENERATION_KEYS}
    diagrams: Counter[str] = Counter()
    for job in scorable:
        masked_any = any(job["pii"]["masked"].values())
        _, matches = gold.match_generate(job["prompt"], job["promptHash"], masked_any)
        if not matches:
            raise DecisionInputError(f"export line {job['exportLine']}: matched gold at import, not in the given gold")
        reference = matches[0]
        for item in job["finalIr"]:
            kind = item["type"]
            if kind not in reference.diagrams:
                continue
            scored = score_ir(_wrapped(kind, item["ir"]), _wrapped(kind, reference.diagrams[kind]))
            diagrams[kind] += 1
            for key in GENERATION_KEYS[kind]:
                total = sums[kind].setdefault(key, [0, 0, 0])
                for i, part in enumerate(("tp", "predicted", "gold")):
                    total[i] += int(scored[key][part])
    out["metrics"] = {
        kind: ({"diagrams": diagrams[kind], **{k: _rounded(PRF(*v)) for k, v in sorted(sums[kind].items())}}
               if diagrams[kind] else None)
        for kind in ("usecase", "class")
    }
    return out


# --- failure families and their actions -----------------------------------------------------------------------------

def _data(task: str, what: str, **slice_: str) -> dict[str, Any]:
    return {"kind": "targeted-data", "slice": {"task": task, **slice_}, "what": what}


def _runtime(what: str) -> dict[str, Any]:
    return {"kind": "runtime", "slice": None, "what": what}


_ADD_KEEPING = ("edit records whose instruction only adds (an actor, a use case, a class, a relation) to a diagram "
                "with several actors, generalizations and constraints; the gold keeps every existing element, "
                "relation and constraint unchanged")
ACTIONS: dict[str, list[dict[str, Any]]] = {
    "edit:unrequested-delete": [_data("edit", _ADD_KEEPING, op="create", family="node", diagram="usecase"),
                                _data("edit", _ADD_KEEPING, op="create", family="relation", diagram="usecase")],
    "edit:op-mismatch": [_data("edit", _ADD_KEEPING, op="create", family="node", diagram="usecase")],
    "edit:missing-endpoint": [
        _data("edit", "the same add-only records: the dangling relation comes from an element the answer dropped",
              op="create", family="node", diagram="usecase"),
        _data("edit", "delete records whose gold removes the element's relations and constraints with it",
              op="delete", family="node", diagram="usecase"),
    ],
    "usecase:orphan-usecase": [
        _data("usecase", "requirements with secondary actors and use cases reached only through include/extend; the "
              "gold links every use case to an actor, directly or through include/extend"),
        _data("repair", "orphan-usecase errors whose fix adds the missing association from the requirements, not a "
              "deletion of the use case", mode="semantic", diagram="usecase", lintCode="orphan-usecase"),
    ],
    "class:unknown-type": [
        _data("class", "attributes and parameters typed only with primitives, declared classes/enums and List<T> of "
              "those"),
        _data("repair", "unknown-type errors", mode="structural", diagram="class", lintCode="unknown-type"),
    ],
    "class:enum-relation": [
        _data("class", "enums reached only by dependency from the classes whose attributes use them, never by "
              "association/aggregation/composition"),
        _data("repair", "enum-relation errors", mode="structural", diagram="class", lintCode="enum-relation"),
    ],
    "class:enum-dependency": [_runtime(
        "none needed: the service's deterministic enum-dependency fix restores the edge without loss; keep it on")],
    "output:rejected": [_runtime("check the output token limit and truncation of long class answers; the "
                                     "format retry already recovers it")],
    "call:model-error": [_runtime("serving: the local model answered HTTP 500; check Ollama memory/timeout and the "
                                  "fallback key")],
    "call:timeout": [_runtime("serving: model call timeouts; check AI_MODEL_TIMEOUT_S and generation length")],
    "fallback": [_runtime("serving: the fine-tuned model was bypassed; find why the primary failed")],
}
_UNMAPPED = [{"kind": "review", "slice": None, "what": "no action rule for this family: read its jobs before generating "
                                                       "data"}]


def _family_name(kind: str, code: str) -> str:
    return "output:rejected" if code.startswith("output.") else f"{kind}:{code}"


def _families(jobs: list[dict[str, Any]], steps: list[Step], fallback: dict[str, Any]) -> list[dict[str, Any]]:
    answered = [s for s in steps if s.answered]
    families: dict[str, dict[str, Any]] = {}

    def add(name: str, unit: str, denominator: int, lines: list[int], *, gate: str | None, **extra: Any) -> None:
        families[name] = {
            "family": name,
            "unit": unit,
            **rate(len(lines), denominator),
            "gateMetric": gate,
            "exportLines": sorted(lines),
            **extra,
            "actions": ACTIONS.get(name, _UNMAPPED),
        }

    by_code: dict[str, list[Step]] = {}
    for step in answered:
        for code in step.first.raw_codes:
            by_code.setdefault(_family_name(step.kind, code), []).append(step)
    for name, hit in by_code.items():
        kinds = {s.kind for s in hit}
        pool = [s for s in answered if s.kind in kinds]
        add(name, f"answered {'/'.join(sorted(kinds))} step, first answer", len(pool),
            [s.job["exportLine"] for s in hit], gate="lintPassBeforeRepair",
            fixedByService=sum(1 for s in hit if s.first.service_clean),
            stillFailingAfterRepair=sum(1 for s in hit if not s.last.service_clean))
    edits = [j for j in jobs if j["task"] == "edit" and j["status"] == "succeeded"]
    for tag, name in (("changeset-unrequested-delete", "edit:unrequested-delete"),
                      ("changeset-op-mismatch", "edit:op-mismatch")):
        lines = [j["exportLine"] for j in edits if tag in j["classification"]["tags"]]
        if lines:
            add(name, "succeeded edit job", len(edits), lines, gate=None)
    for code, name in (("model-error", "call:model-error"), ("timeout", "call:timeout")):
        lines = sorted({j["exportLine"] for j in jobs for a in j["attempts"]
                        if a["outcome"] in NO_ANSWER and (a["errorCode"] or a["outcome"]) == code})
        if lines:
            add(name, "real-model job", len(jobs), lines, gate=None)
    if fallback["jobs"]["numerator"]:
        lines = [j["exportLine"] for j in jobs
                 if j["totals"]["fallbackUsed"] or any(a["fallback"] for a in j["attempts"])]
        add("fallback", "real-model job", len(jobs), lines, gate="fallbackRate")
    # Priority: highest share, then most occurrences, then name.
    return sorted(families.values(),
                  key=lambda f: (-Fraction(f["numerator"], f["denominator"] or 1), -f["numerator"], f["family"]))


# --- the decision ---------------------------------------------------------------------------------------------------

def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_import(directory: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    rows = [json.loads(line) for line in (directory / "jobs.jsonl").read_text(encoding="utf-8").splitlines() if line]
    if manifest["importId"] != directory.name:
        raise DecisionInputError(f"{directory} holds import {manifest['importId']}: not a frozen import directory")
    if len(rows) != manifest["counts"]["processed"]:
        raise DecisionInputError(f"jobs.jsonl has {len(rows)} rows, the manifest {manifest['counts']['processed']}")
    origins = Counter(row["origin"] for row in rows)
    if any(origins[o] != n for o, n in manifest["axes"]["origin"].items()) or sum(origins.values()) != len(rows):
        raise DecisionInputError("jobs.jsonl origins disagree with the manifest")
    if any(row["normVersion"] != manifest["normVersion"] for row in rows):
        raise DecisionInputError("jobs.jsonl rows of another normalisation version")
    return manifest, rows


def decide(directory: Path, gold: GoldIndex | None = None) -> dict[str, Any]:
    manifest, rows = load_import(directory)
    if gold is not None and gold.fingerprint != manifest["gold"]["fingerprint"]:
        raise DecisionInputError("the gold differs from the gold this import was matched against; import again")
    jobs = [row for row in rows if row["origin"] == "model"]
    if not jobs:
        raise DecisionInputError("no real-model job in this import: nothing to decide on")
    steps = [step for job in jobs for step in steps_of(job)]
    answered = [s for s in steps if s.answered]

    before = _lint_rates(answered, clean="raw_clean", which="first")
    fallback = _fallback(jobs)
    fallback_rate = Fraction(fallback["jobs"]["numerator"], fallback["jobs"]["denominator"])
    lint_rate = Fraction(before["all"]["numerator"], before["all"]["denominator"]) if answered else None
    if lint_rate is None:
        raise DecisionInputError("no real-model step returned an answer: lint pass before repair is undefined")
    triggers = {"fallbackRate": fallback_rate > FALLBACK_RATE_MAX,
                "lintPassBeforeRepair": lint_rate < LINT_PASS_BEFORE_REPAIR_MIN}
    service_before = _lint_rates(answered, clean="service_clean", which="first")
    service_parsed = _lint_rates(answered, clean="service_clean", which="first", skip_unparsed=True)

    return {
        "decisionVersion": DECISION_VERSION,
        "input": {
            "importId": manifest["importId"],
            "exportSha256": manifest["export"]["sha256"],
            "manifestSha256": _sha256(directory / "manifest.json"),
            "jobsSha256": _sha256(directory / "jobs.jsonl"),
            "normVersion": manifest["normVersion"],
            "rulesVersion": manifest["rulesVersion"],
            "goldFingerprint": manifest["gold"]["fingerprint"],
            "metricSource": "uml_eval.release.score_record lintClean; uml_eval.metrics.score_ir",
        },
        "population": {
            "processedJobs": len(rows),
            "excludedByOrigin": {o: n for o, n in sorted(Counter(r["origin"] for r in rows).items()) if o != "model"},
            "realModelJobs": len(jobs),
            "byTask": dict(sorted(Counter(j["task"] for j in jobs).items())),
            "byStatus": dict(sorted(Counter(j["status"] for j in jobs).items())),
            "steps": len(steps),
            "answeredSteps": len(answered),
            "unansweredSteps": len(steps) - len(answered),
            "stepsByKind": {k: sum(1 for s in answered if s.kind == k) for k in STEP_KINDS},
        },
        "gate": {
            "rule": "v3 required if fallbackRate > 10% OR lintPassBeforeRepair < 85%",
            "fallbackRate": {**fallback["jobs"], "threshold": "> 0.10", "triggers": triggers["fallbackRate"]},
            "lintPassBeforeRepair": {**before["all"], "threshold": "< 0.85",
                                     "triggers": triggers["lintPassBeforeRepair"]},
            "outcome": "v3-required" if any(triggers.values()) else "skip-v3",
            "triggeredBy": [name for name, hit in triggers.items() if hit],
        },
        "lintPass": {
            "definition": "first answer = before repair, last answer = after repair; per answered step",
            "beforeRepair": before,
            "afterRepair": _lint_rates(answered, clean="raw_clean", which="last"),
            "serviceView": {
                "definition": "lint as the service recorded it, after its deterministic fixes",
                "beforeRepair": service_before,
                "beforeRepairParsedOnly": service_parsed,
                "afterRepair": _lint_rates(answered, clean="service_clean", which="last"),
            },
            # Whether the lint condition would fire under each reading; only w3Raw decides.
            "gateUnderEachView": {
                "w3Raw": triggers["lintPassBeforeRepair"],
                "serviceAfterFixes": _below(service_before["all"], LINT_PASS_BEFORE_REPAIR_MIN),
                "serviceAfterFixesParsedOnly": _below(service_parsed["all"], LINT_PASS_BEFORE_REPAIR_MIN),
            },
        },
        "fallback": fallback,
        "repair": _repair(answered),
        "edit": _edits(jobs, steps),
        "generationVsGold": _generation(jobs, gold),
        "failureFamilies": _families(jobs, steps, fallback),
    }


def render(record: dict[str, Any]) -> bytes:
    return (json.dumps(record, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8")
