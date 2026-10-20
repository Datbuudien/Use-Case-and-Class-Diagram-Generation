"""The final model decision (W8, part 4): does the fine-tune on uml-v1.2.0 (v3) replace the demo model (v1)?

    py -m uml_eval decide-model --release <datasets/uml-v1.2.0> \\
        --incumbent v1=runs/v3/preds-ft-v1.jsonl --candidate v3=runs/v3/preds-ft-v3.jsonl \\
        --incumbent-product product/imports/<id-v1> --candidate-product product/imports/<id-v3> \\
        --out reports/w8-model-decision.json [--check]

Two pieces of evidence, each produced for both models under one configuration:
- test: predictions on the frozen test split (151 records, the stored prompts, greedy, thinking off, one attempt), both
  models generated in the same Kaggle session by the same notebook, scored here with `release.score_release`;
- product: the product failure slice replayed through the running platform — the same 11 requirement texts and the
  same edit instruction (`Web/e2e/load/ai-latency.ts`), the same stack, serving and LiteLLM settings, one model after
  the other with the response cache cleared — exported, imported (`product-import`) and read with the v3 gate's own
  definitions (`product_decision`).

The candidate replaces the incumbent only when every check in CHECKS passes ("wins clearly"). The checks and their
thresholds were fixed on 2026-10-20, before any output of the candidate existed; changing one afterwards needs a new
DECISION_VERSION and a stated reason. A missing or incomparable input stops the decision instead of deciding.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from fractions import Fraction
from pathlib import Path
from typing import Any

from .product_decision import Step, decide, load_import, steps_of
from .product_gold import GoldIndex
from .release import score_release

DECISION_VERSION = 1

# --- the pre-registered rule ----------------------------------------------------------------------------------------
TEST_F1_MAX_DROP = Fraction(2, 100)  # no headline micro-F1 of the test split may drop by more than 2 points
PRODUCT_NET_STEP_WINS_MIN = 3  # paired product steps clean before repair: candidate-only minus incumbent-only
FALLBACK_RATE_MAX = Fraction(10, 100)
LATENCY_RATIO_MAX = Fraction(125, 100)  # job p50 per task
TOKENS_RATIO_MAX = Fraction(125, 100)  # tokens (in + out) per job: the cost of a local model
HEADLINE = {
    "task=usecase": ("actors", "useCases", "useCaseRelationsTyped"),
    "task=class": ("classes", "enums", "attributesTyped", "methods", "classRelationsTyped"),
    "task=edit": ("changes",),
    "task=repair": ("changes",),
}
# Test groups that hold the product failure families v3 targets; reported side by side, not gated (small n).
TARGET_GROUPS = ("edit:usecase:create", "edit:usecase:delete", "edit:class:create", "repair:semantic",
                 "repair:structural", "task=usecase", "task=class")
GATE_LINT_MIN = Fraction(85, 100)  # the W8 gate threshold, reported for the candidate (informational)
CHECKS = ("test.forbiddenOutput", "test.schemaValid", "test.lintClean", "test.<task>.<metric> (headline F1)",
          "product.lintPassBeforeRepair", "product.fallback", "product.succeeded", "product.unrequestedDelete",
          "product.<task>.jobP50Ms", "product.<task>.tokensPerJob")


class ModelDecisionError(RuntimeError):
    """The evidence cannot support a decision: missing, incomplete or not comparable."""


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _frac(value: Fraction | None) -> str | None:
    return None if value is None else f"{value.numerator}/{value.denominator}"


# --- test split -----------------------------------------------------------------------------------------------------

def _f1(group: dict[str, Any], key: str) -> Fraction:
    """Micro F1 as an exact fraction from the summed counts: 2tp / (pred + gold)."""

    prf = group[key]
    total = prf["predicted"] + prf["gold"]
    return Fraction(2 * prf["tp"], total) if total else Fraction(1)


def _read_preds(path: Path) -> dict[int, dict[str, Any]]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return {int(row["line"]): row for row in rows}


def _test_side(release: Path, preds: Path) -> dict[str, Any]:
    report = score_release(release, preds)
    if report["missing"]:
        raise ModelDecisionError(f"{preds}: {report['missing']} test records have no prediction")
    rows = report["records"]
    raw = _read_preds(preds)
    count = lambda flag: sum(1 for r in rows if r[flag])
    return {
        "report": report,
        "summary": {
            "predictions": preds.name,
            "predictionsSha256": _sha256(preds),
            "model": report["model"],
            "records": len(rows),
            "schemaValid": count("schemaValid"),
            "lintClean": count("lintClean"),
            "forbiddenOutput": count("forbiddenOutput"),
            "notJson": sum(1 for r in rows if not r["jsonLenient"]),
            "truncated": sum(1 for p in raw.values() if p.get("truncated")),
            "secondsPerRecord": round(report["secondsPerRecord"], 1) if report["secondsPerRecord"] else None,
            "tokensOutPerRecord": round(sum(p.get("tokensOut", 0) for p in raw.values()) / len(raw), 1),
            "headlineF1": {g: {k: round(float(_f1(report["groups"][g], k)), 4) for k in keys}
                           for g, keys in HEADLINE.items()},
            "targetGroups": {
                g: {"records": report["groups"][g]["records"],
                    "lintClean": round(report["groups"][g]["lintClean"], 4),
                    **({"changesF1": round(float(_f1(report["groups"][g], "changes")), 4)}
                       if "changes" in report["groups"][g] else {}),
                    **({"untouchedKept": round(report["groups"][g]["untouchedKept"], 4)}
                       if "untouchedKept" in report["groups"][g] else {})}
                for g in TARGET_GROUPS if g in report["groups"]
            },
        },
    }


def _paired(a: dict[Any, bool], b: dict[Any, bool]) -> dict[str, int]:
    keys = set(a) | set(b)
    return {"pairs": len(keys),
            "bothPass": sum(1 for k in keys if a.get(k) and b.get(k)),
            "candidateOnly": sum(1 for k in keys if b.get(k) and not a.get(k)),
            "incumbentOnly": sum(1 for k in keys if a.get(k) and not b.get(k)),
            "neither": sum(1 for k in keys if not a.get(k) and not b.get(k))}


# --- product replay -------------------------------------------------------------------------------------------------

def _p50(values: list[int]) -> int | None:
    """Median with linear interpolation, as Web/e2e/load/ai-latency.ts reports it."""

    if not values:
        return None
    ordered = sorted(values)
    rank = (len(ordered) - 1) / 2
    low, high = math.floor(rank), math.ceil(rank)
    return round(ordered[low] + (ordered[high] - ordered[low]) * (rank - low))


def _step_key(step: Step, prompt_of_project: dict[str, str]) -> tuple[str, str]:
    job = step.job
    if job["task"] == "edit":  # an edit works on the diagram its project's generate job made
        anchor = prompt_of_project.get(job["projectRef"])
        if anchor is None:
            raise ModelDecisionError(f"export line {job['exportLine']}: an edit without a generate job in its project")
        return anchor, "edit"
    return job["promptHash"], step.kind


def _product_side(directory: Path, gold: GoldIndex | None) -> dict[str, Any]:
    _, rows = load_import(directory)
    jobs = [row for row in rows if row["origin"] == "model"]
    if not jobs:
        raise ModelDecisionError(f"{directory.name}: no real-model job")
    if any(a.get("cacheHit") for job in jobs for a in job["attempts"]):
        raise ModelDecisionError(f"{directory.name}: a model call was answered from the LiteLLM cache; clear "
                                 "litellm.cache:* in Redis and replay again")
    generate = [j for j in jobs if j["task"] == "generate"]
    prompt_of_project: dict[str, str] = {}
    for job in generate:
        if prompt_of_project.setdefault(job["projectRef"], job["promptHash"]) != job["promptHash"]:
            raise ModelDecisionError(f"{directory.name}: two generate jobs in one project; one replay = one project "
                                     "per requirement text")
    clean: dict[tuple[str, str], bool] = {}
    for job in jobs:
        for step in steps_of(job):
            key = _step_key(step, prompt_of_project)
            if key in clean:
                raise ModelDecisionError(f"{directory.name}: step {key} twice; replay each requirement text once")
            clean[key] = step.answered and step.first.raw_clean
    record = decide(directory, gold)
    by_task: dict[str, Any] = {}
    for task in ("generate", "edit"):
        own = [j for j in jobs if j["task"] == task]
        done = [j for j in own if j["status"] == "succeeded"]
        by_task[task] = {
            "jobs": len(own),
            "succeeded": len(done),
            "jobP50Ms": _p50([j["totals"]["durationMs"] for j in done]),
            "tokensPerJob": round(sum(j["totals"]["tokensIn"] + j["totals"]["tokensOut"] for j in own) / len(own))
            if own else None,
        }
    return {
        "clean": clean,
        "editInstructions": sorted({j["promptHash"] for j in jobs if j["task"] == "edit"}),
        "generatePrompts": sorted({j["promptHash"] for j in generate}),
        "summary": {
            "importId": directory.name,
            "jobsSha256": _sha256(directory / "jobs.jsonl"),
            "realModelJobs": len(jobs),
            "succeeded": sum(1 for j in jobs if j["status"] == "succeeded"),
            "lintPassBeforeRepair": record["gate"]["lintPassBeforeRepair"],
            "lintPassAfterRepair": record["lintPass"]["afterRepair"]["all"],
            "fallbackJobs": record["fallback"]["jobs"],
            "unrequestedDelete": record["edit"]["unrequestedDelete"],
            "costUsd": round(sum(a["costUsd"] or 0 for j in jobs for a in j["attempts"]), 6),
            "byTask": by_task,
            "failureFamilies": {f["family"]: f"{f['numerator']}/{f['denominator']}"
                                for f in record["failureFamilies"]},
        },
    }


# --- the decision ---------------------------------------------------------------------------------------------------

def _check(checks: list[dict[str, Any]], name: str, rule: str, incumbent: Any, candidate: Any, ok: bool) -> None:
    checks.append({"check": name, "rule": rule, "incumbent": incumbent, "candidate": candidate, "pass": ok})


def _share(part: dict[str, Any]) -> Fraction:
    return Fraction(part["numerator"], part["denominator"]) if part["denominator"] else Fraction(0)


def decide_model(release: Path, incumbent: tuple[str, Path], candidate: tuple[str, Path],
                 incumbent_product: Path, candidate_product: Path, gold: GoldIndex | None = None) -> dict[str, Any]:
    (inc_name, inc_preds), (cand_name, cand_preds) = incumbent, candidate
    outputs_a, outputs_b = _read_preds(inc_preds), _read_preds(cand_preds)
    if {k: v.get("output") for k, v in outputs_a.items()} == {k: v.get("output") for k, v in outputs_b.items()}:
        raise ModelDecisionError("the two prediction files hold identical answers; pass each model's own predictions")
    if incumbent_product.resolve() == candidate_product.resolve():
        raise ModelDecisionError("the two product imports are the same directory")
    test_a, test_b = _test_side(release, inc_preds), _test_side(release, cand_preds)
    prod_a, prod_b = _product_side(incumbent_product, gold), _product_side(candidate_product, gold)
    for key in ("generatePrompts", "editInstructions"):
        if prod_a[key] != prod_b[key]:
            raise ModelDecisionError(f"the two replays differ in {key}: not the same product slice")

    a, b = test_a["summary"], test_b["summary"]
    checks: list[dict[str, Any]] = []
    bad_a, bad_b = a["forbiddenOutput"] + a["notJson"], b["forbiddenOutput"] + b["notJson"]
    _check(checks, "test.forbiddenOutput", "records with extra text or no JSON object: candidate <= incumbent",
           bad_a, bad_b, bad_b <= bad_a)
    _check(checks, "test.schemaValid", "schema-valid records: candidate >= incumbent", a["schemaValid"],
           b["schemaValid"], b["schemaValid"] >= a["schemaValid"])
    _check(checks, "test.lintClean", "lint-clean records (no repair): candidate >= incumbent", a["lintClean"],
           b["lintClean"], b["lintClean"] >= a["lintClean"])
    groups_a, groups_b = test_a["report"]["groups"], test_b["report"]["groups"]
    for group, keys in HEADLINE.items():
        for key in keys:
            fa, fb = _f1(groups_a[group], key), _f1(groups_b[group], key)
            _check(checks, f"test.{group}.{key}", "micro F1: candidate >= incumbent - 0.02", round(float(fa), 4),
                   round(float(fb), 4), fb >= fa - TEST_F1_MAX_DROP)

    pa, pb = prod_a["summary"], prod_b["summary"]
    paired = _paired(prod_a["clean"], prod_b["clean"])
    net = paired["candidateOnly"] - paired["incumbentOnly"]
    _check(checks, "product.lintPassBeforeRepair",
           f"paired steps clean before repair: candidate-only - incumbent-only >= {PRODUCT_NET_STEP_WINS_MIN}",
           paired["incumbentOnly"], paired["candidateOnly"], net >= PRODUCT_NET_STEP_WINS_MIN)
    fa_, fb_ = _share(pa["fallbackJobs"]), _share(pb["fallbackJobs"])
    _check(checks, "product.fallback", "fallback job rate: candidate <= incumbent and <= 10%", _frac(fa_), _frac(fb_),
           fb_ <= fa_ and fb_ <= FALLBACK_RATE_MAX)
    _check(checks, "product.succeeded", "succeeded jobs: candidate >= incumbent", pa["succeeded"], pb["succeeded"],
           pb["succeeded"] >= pa["succeeded"])
    da, db = pa["unrequestedDelete"]["numerator"], pb["unrequestedDelete"]["numerator"]
    _check(checks, "product.unrequestedDelete", "edits deleting what was not asked: candidate <= incumbent", da, db,
           db <= da)
    for task in ("generate", "edit"):
        la, lb = pa["byTask"][task]["jobP50Ms"], pb["byTask"][task]["jobP50Ms"]
        _check(checks, f"product.{task}.jobP50Ms", "job p50: candidate <= 1.25 x incumbent", la, lb,
               la is not None and lb is not None and Fraction(lb) <= LATENCY_RATIO_MAX * la)
        ta, tb = pa["byTask"][task]["tokensPerJob"], pb["byTask"][task]["tokensPerJob"]
        _check(checks, f"product.{task}.tokensPerJob", "tokens per job (cost): candidate <= 1.25 x incumbent", ta, tb,
               ta is not None and tb is not None and Fraction(tb) <= TOKENS_RATIO_MAX * ta)

    failed = [c["check"] for c in checks if not c["pass"]]
    test_pairs = _paired({r["line"]: r["lintClean"] for r in test_a["report"]["records"]},
                         {r["line"]: r["lintClean"] for r in test_b["report"]["records"]})
    same_output = sum(1 for line, row in outputs_a.items()
                      if (outputs_b.get(line) or {}).get("output") == row["output"])
    return {
        "decisionVersion": DECISION_VERSION,
        "incumbent": inc_name,
        "candidate": cand_name,
        "rule": "switch only if every check passes; thresholds fixed 2026-10-20 before the candidate existed",
        "outcome": "switch" if not failed else "keep",
        "failedChecks": failed,
        "checks": checks,
        "test": {
            "release": test_a["report"]["release"],
            "testSha256": _sha256(release / "test.jsonl"),
            inc_name: a,
            cand_name: b,
            "pairedLintClean": test_pairs,
            "identicalOutputs": same_output,
        },
        "product": {
            inc_name: pa,
            cand_name: pb,
            "pairedStepsCleanBeforeRepair": paired,
            "candidateMeetsGate": _share(pb["lintPassBeforeRepair"]) >= GATE_LINT_MIN,
            "steps": sorted(f"{prompt[:12]}:{kind}" for prompt, kind in set(prod_a["clean"]) | set(prod_b["clean"])),
            "byKind": dict(sorted(Counter(kind for _, kind in set(prod_a["clean"]) | set(prod_b["clean"])).items())),
        },
    }


def render(record: dict[str, Any]) -> bytes:
    return (json.dumps(record, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8")


__all__ = ["CHECKS", "DECISION_VERSION", "ModelDecisionError", "decide_model", "render"]
