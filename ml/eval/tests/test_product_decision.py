from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from typing import Any

import pytest

from uml_eval.cli import main
from uml_eval.product_decision import (
    ACTIONS,
    FIX_IMPLIES,
    DecisionInputError,
    decide,
    implied_code,
    rate,
    render,
)
from uml_eval.product_gold import GOLDEN_DIR, load_gold, prompt_sha256
from uml_eval.product_import import import_export, load_mock_sample

GOLD = load_gold(release=None)
MOCK = load_mock_sample()
SAMPLE_002 = json.loads((GOLDEN_DIR / "sample_002.json").read_text(encoding="utf-8"))
ADD_ACTOR = "Add an actor Auditor who reviews loans."


def _attempt(seq: int, step: str, attempt: int = 0, outcome: str = "accepted", **extra: Any) -> dict[str, Any]:
    return {
        "seq": seq, "step": step, "attempt": attempt, "modelRequested": "uml-default", "modelActual": "uml-ollama",
        "outcome": outcome, "errorCode": None, "lintErrors": [], "fixes": [], "latencyMs": 40000,
        "tokensIn": 3000, "tokensOut": 900, "cacheHit": False, "fallback": False, "costUsd": 0.0, **extra,
    }


def _lint(*codes: str) -> list[dict[str, str]]:
    return [{"code": code, "path": "usecase", "message": code} for code in codes]


def _change(op: str, kind: str, name: str, ref: str = "x1") -> dict[str, Any]:
    return {"op": op, "kind": kind, "name": name, "ref": ref, "diagram": "usecase", "diagramId": "d1", "key": "k"}


def _job(n: int, attempts: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    prompt = extra.pop("prompt", f"Requirements text number {n}.")
    job = {
        "exportVersion": 1,
        "jobId": f"00000000-0000-4000-8000-{n:012d}",
        "createdAt": f"2026-10-19T07:{n:02d}:00+00:00",
        "startedAt": f"2026-10-19T07:{n:02d}:01+00:00",
        "finishedAt": f"2026-10-19T07:{n:02d}:40+00:00",
        "task": "generate",
        "status": "succeeded",
        "language": "en",
        "targets": ["usecase", "class"],
        "promptVersion": "1.2.0",
        "requirementsSource": "prompt",
        "prompt": prompt,
        "promptHash": prompt_sha256(prompt),
        "inputChars": len(prompt),
        "pii": {"scrubbed": True, "storedRaw": False, "masked": {"email": 0, "url": 0, "phone": 0, "name": 0}},
        "userRef": "u1", "projectRef": "p1",
        "modelRequested": "uml-default",
        "modelsActual": ["uml-ollama"],
        "finalIr": None,
        "changeSet": [_change("added", "actor", "Member")],
        "warnings": None,
        "errorCode": None,
        "error": None,
        "attempts": attempts,
        "totals": {"attempts": len(attempts), "repairRounds": max(a["attempt"] for a in attempts),
                   "modelLatencyMs": 40000, "durationMs": 40000, "tokensIn": 3000, "tokensOut": 900,
                   "fallbackUsed": any(a["fallback"] for a in attempts), "cacheHits": 0},
    }
    job.update(extra)
    return job


def _edit(n: int, change_set: list[dict[str, Any]], fixes: list[str] | None = None) -> dict[str, Any]:
    return _job(n, [_attempt(1, "edit", fixes=fixes or [])], task="edit", targets=[], prompt=ADD_ACTOR,
                requirementsSource="previous-job", changeSet=change_set)


def _failed(n: int, code: str, attempts: list[dict[str, Any]], **error: Any) -> dict[str, Any]:
    return _job(n, attempts, status="failed", errorCode=code, changeSet=None,
                error={"code": code, "message": "x", **error})


def _scenario() -> list[dict[str, Any]]:
    """Seven real-model jobs and one mock. Hand count, per answered step (first answer / last answer):

    A uc  orphan-usecase -> repaired clean       raw F / T   service F / T
    A cl  clean after an enum-dependency fix     raw F / F   service T / T
    B uc  clean                                  raw T / T   service T / T
    B cl  invalid JSON, retry clean              raw F / T   service F / T  (rejected: not parsed)
    C uc  clean                                  raw T / T   service T / T
    C cl  model error: unanswered, not counted
    D ed  dropped an actor, relation cascaded    raw F / F   service T / T  (unrequested delete)
    E ed  clean                                  raw T / T   service T / T
    F uc  orphan-usecase three times, failed     raw F / F   service F / F
    8 answered steps. Before repair: raw 3/8 (B uc, C uc, E ed); service 5/8; service parsed-only 5/7.
    After repair: raw 5/8 (A uc, B uc, B cl, C uc, E ed); service 7/8 (all but F uc).
    Fallback: 0/6 jobs; C's failed call gives the upper bound 1/6.
    """

    a = _job(1, [_attempt(1, "usecase", outcome="repair", lintErrors=_lint("orphan-usecase")),
                 _attempt(2, "usecase", 1),
                 _attempt(3, "class", fixes=["enum-dependency:remove:e4"])])
    b = _job(2, [_attempt(1, "usecase"),
                 _attempt(2, "class", outcome="rejected", errorCode="output.invalid_json",
                          lintErrors=[{"code": "output.invalid_json", "path": "", "message": "x"}]),
                 _attempt(3, "class")])
    c = _failed(3, "model-error", [_attempt(1, "usecase"),
                                   _attempt(2, "class", outcome="error", errorCode="model-error",
                                            modelActual="uml-default")])
    d = _edit(4, [_change("added", "actor", "Auditor"), _change("deleted", "actor", "Clerk", "a2"),
                  _change("deleted", "relation", "association", "r2")], fixes=["cascade:relation:r2"])
    e = _edit(5, [_change("added", "actor", "Auditor")])
    f = _failed(6, "lint-unrecoverable",
                [_attempt(i, "usecase", i - 1, outcome="repair", lintErrors=_lint("orphan-usecase")) for i in (1, 2, 3)],
                lintErrors=_lint("orphan-usecase"))
    mock = _job(7, [_attempt(1, "usecase", outcome="repair", lintErrors=_lint("dup-name")), _attempt(2, "usecase", 1)],
                prompt="[mock:rename] anything")
    return [a, b, c, d, e, f, mock]


def _import(tmp_path: Path, jobs: list[dict[str, Any]], name: str = "export.jsonl") -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    export = tmp_path / name
    export.write_text("".join(json.dumps(j) + "\n" for j in jobs), encoding="utf-8")
    return import_export(export, tmp_path / "imports", gold=GOLD, mock_sample=MOCK).directory


def _share(record: dict[str, Any], *path: str) -> tuple[int, int]:
    node: Any = record
    for key in path:
        node = node[key]
    return node["numerator"], node["denominator"]


# --- the numbers ----------------------------------------------------------------------------------------------------

def test_scenario_counts_by_hand(tmp_path: Path) -> None:
    record = decide(_import(tmp_path, _scenario()), GOLD)

    assert record["population"]["realModelJobs"] == 6
    assert record["population"]["excludedByOrigin"] == {"mock": 1}  # the mock's dup-name never counts
    assert record["population"]["answeredSteps"] == 8
    assert record["population"]["unansweredSteps"] == 1
    lint = record["lintPass"]
    assert _share(lint, "beforeRepair", "all") == (3, 8)
    assert _share(lint, "beforeRepair", "usecase") == (2, 4)  # B, C clean; A, F orphan
    assert _share(lint, "beforeRepair", "class") == (0, 2)  # A fixed by the service, B not parsed
    assert _share(lint, "beforeRepair", "edit") == (1, 2)
    assert _share(lint, "afterRepair", "all") == (5, 8)
    assert _share(lint, "serviceView", "beforeRepair", "all") == (5, 8)
    assert _share(lint, "serviceView", "beforeRepairParsedOnly", "all") == (5, 7)
    assert _share(lint, "serviceView", "afterRepair", "all") == (7, 8)
    assert lint["gateUnderEachView"] == {"w3Raw": True, "serviceAfterFixes": True, "serviceAfterFixesParsedOnly": True}

    fallback = record["fallback"]
    assert _share(fallback, "jobs") == (0, 6)
    assert _share(fallback, "jobsUpperBound") == (1, 6)
    assert _share(fallback, "answeredCalls") == (0, 12)  # 13 calls, C's class call failed
    assert fallback["failedCalls"] == 1

    gate = record["gate"]
    assert gate["outcome"] == "v3-required"
    assert gate["triggeredBy"] == ["lintPassBeforeRepair"]
    assert _share(gate, "lintPassBeforeRepair") == (3, 8)


def test_repair_and_edit_sections(tmp_path: Path) -> None:
    record = decide(_import(tmp_path, _scenario()), GOLD)

    repair = record["repair"]
    assert _share(repair, "stepsEnteringRepair") == (2, 8)  # A uc, F uc
    assert _share(repair, "recovered") == (1, 2)
    assert _share(repair, "unrecovered") == (1, 2)
    assert repair["roundsUsed"] == {"1": 1, "2": 1}
    assert repair["unrecoveredSameCodesEveryRound"] == 1
    assert repair["codesAtEntry"] == {"orphan-usecase": 2}
    assert _share(repair, "formatRejectedFirstAnswers") == (1, 8)
    assert _share(repair, "formatRecoveredByRetry") == (1, 1)

    edit = record["edit"]
    assert edit["jobs"] == edit["succeeded"] == 2
    assert edit["distinctInstructions"] == 1
    assert _share(edit, "unrequestedDelete") == (1, 2)
    assert _share(edit, "requestedOpApplied") == (2, 2)
    assert _share(edit, "danglingReferenceInAnswer") == (1, 2)
    assert _share(edit, "ok") == (1, 2)


def test_failure_families_carry_counts_evidence_and_actions(tmp_path: Path) -> None:
    families = {f["family"]: f for f in decide(_import(tmp_path, _scenario()), GOLD)["failureFamilies"]}

    assert set(families) == {"usecase:orphan-usecase", "class:enum-dependency", "output:rejected",
                             "edit:missing-endpoint", "edit:unrequested-delete", "call:model-error"}
    orphan = families["usecase:orphan-usecase"]
    assert (orphan["numerator"], orphan["denominator"]) == (2, 4)
    assert orphan["gateMetric"] == "lintPassBeforeRepair"
    assert (orphan["fixedByService"], orphan["stillFailingAfterRepair"]) == (0, 1)
    assert [a["kind"] for a in orphan["actions"]] == ["targeted-data", "targeted-data"]
    assert families["class:enum-dependency"]["fixedByService"] == 1
    assert families["class:enum-dependency"]["actions"][0]["kind"] == "runtime"
    delete = families["edit:unrequested-delete"]
    assert (delete["numerator"], delete["denominator"], delete["gateMetric"]) == (1, 2, None)
    assert delete["actions"][0]["slice"] == {"task": "edit", "op": "create", "family": "node", "diagram": "usecase"}
    assert (families["call:model-error"]["numerator"], families["call:model-error"]["denominator"]) == (1, 6)
    # five families share 1/2; orphan-usecase (2 of 4) leads them by occurrences, then names decide
    order = [f["family"] for f in decide(_import(tmp_path, _scenario()), GOLD)["failureFamilies"]]
    assert order == ["usecase:orphan-usecase", "class:enum-dependency", "edit:missing-endpoint",
                     "edit:unrequested-delete", "output:rejected", "call:model-error"]


def test_an_unmapped_family_asks_for_review(tmp_path: Path) -> None:
    job = _job(1, [_attempt(1, "usecase", outcome="repair", lintErrors=_lint("cycle")), _attempt(2, "usecase", 1),
                   _attempt(3, "class")])
    family = decide(_import(tmp_path, [job]), GOLD)["failureFamilies"][0]
    assert family["family"] == "usecase:cycle"
    assert family["actions"][0]["kind"] == "review"


# --- the gate -------------------------------------------------------------------------------------------------------

def _clean(n: int, **extra: Any) -> dict[str, Any]:
    return _job(n, [_attempt(1, "usecase", **extra), _attempt(2, "class", **extra)])


def test_gate_skips_when_both_conditions_hold(tmp_path: Path) -> None:
    gate = decide(_import(tmp_path, [_clean(n) for n in range(1, 4)]), GOLD)["gate"]
    assert gate["outcome"] == "skip-v3"
    assert gate["triggeredBy"] == []


def test_gate_thresholds_are_strict_and_exact(tmp_path: Path) -> None:
    # 17/20 = 0.85 exactly is not below 85 %; 1/10 = 0.10 exactly is not above 10 %.
    jobs = [_clean(n) for n in range(1, 8)]  # 14 clean steps
    jobs += [_job(n, [_attempt(1, "usecase", outcome="repair", lintErrors=_lint("orphan-usecase")),
                      _attempt(2, "usecase", 1), _attempt(3, "class")]) for n in (8, 9, 10)]  # 3 dirty + 3 clean
    jobs[0] = _job(1, [_attempt(1, "usecase", fallback=True, modelActual="uml-gemini-flash"),
                       _attempt(2, "class", fallback=True, modelActual="uml-gemini-flash")])
    gate = decide(_import(tmp_path, jobs), GOLD)["gate"]
    assert _share(gate, "lintPassBeforeRepair") == (17, 20)
    assert _share(gate, "fallbackRate") == (1, 10)
    assert gate["outcome"] == "skip-v3"

    one_more = jobs + [_job(11, [_attempt(1, "usecase", fallback=True)])]  # 2/11 > 10 %; lint 18/21 > 85 %
    gate = decide(_import(tmp_path / "b", one_more), GOLD)["gate"]
    assert gate["triggeredBy"] == ["fallbackRate"]
    assert gate["outcome"] == "v3-required"


def test_a_fallback_answer_is_counted_once_per_job(tmp_path: Path) -> None:
    jobs = [_job(1, [_attempt(1, "usecase", fallback=True), _attempt(2, "class", fallback=True)]), _clean(2)]
    record = decide(_import(tmp_path, jobs), GOLD)
    assert _share(record, "fallback", "jobs") == (1, 2)
    assert _share(record, "fallback", "answeredCalls") == (2, 4)
    assert record["failureFamilies"][0]["family"] == "fallback"


# --- regeneration and inputs ----------------------------------------------------------------------------------------

def test_the_decision_regenerates_byte_for_byte(tmp_path: Path) -> None:
    directory = _import(tmp_path, _scenario())
    first = render(decide(directory, GOLD))
    assert render(decide(directory, GOLD)) == first
    # the same export bytes under another name are the same import, hence the same decision
    again = _import(tmp_path, _scenario(), name="copy.jsonl")
    assert again == directory
    assert render(decide(again, GOLD)) == first
    record = json.loads(first)
    assert record["input"]["importId"] == directory.name
    assert "generatedAt" not in first.decode()  # nothing that changes between runs


def test_cli_writes_then_checks(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    directory = _import(tmp_path, _scenario())
    out = tmp_path / "decision.json"
    args = ["decide-v3", "--import", str(directory), "--out", str(out), "--release", "none"]
    assert main(args) == 0
    assert "v3-required" in capsys.readouterr().out
    assert main(args + ["--check"]) == 0
    out.write_bytes(out.read_bytes().replace(b'"v3-required"', b'"skip-v3"'))
    assert main(args + ["--check"]) == 1
    assert main(["decide-v3", "--import", str(tmp_path / "nowhere"), "--out", str(out)]) == 2


def test_inconsistent_imports_are_refused(tmp_path: Path) -> None:
    directory = _import(tmp_path, _scenario())
    renamed = directory.with_name("0000000000000000")
    directory.rename(renamed)
    with pytest.raises(DecisionInputError, match="not a frozen import"):
        decide(renamed, GOLD)
    renamed.rename(directory)

    jobs = directory / "jobs.jsonl"
    os.chmod(jobs, stat.S_IREAD | stat.S_IWRITE)
    jobs.write_text("".join(jobs.read_text(encoding="utf-8").splitlines(keepends=True)[:-1]), encoding="utf-8")
    with pytest.raises(DecisionInputError, match="rows"):
        decide(directory, GOLD)


def test_other_gold_and_no_evidence_are_refused(tmp_path: Path) -> None:
    with pytest.raises(DecisionInputError, match="gold differs"):
        decide(_import(tmp_path / "a", _scenario()), load_gold(release=None, golden_dir=tmp_path))
    mock_only = [_job(1, [_attempt(1, "usecase")], prompt="[mock:rename] x")]
    with pytest.raises(DecisionInputError, match="no real-model job"):
        decide(_import(tmp_path / "b", mock_only), GOLD)


def test_every_fix_maps_to_a_lint_code_or_stops_the_decision(tmp_path: Path) -> None:
    assert implied_code("cascade:relation:r13") == "missing-endpoint"
    assert implied_code("cascade:constraint:k2") == "missing-target"
    assert implied_code("enum-dependency:add:e5:c1->c3") == "enum-dependency"
    assert implied_code("id:relations[0].id:rel1->r1") == "schema"
    assert set(FIX_IMPLIES.values()) <= {"missing-endpoint", "missing-target", "enum-dependency", "schema"}
    job = _job(1, [_attempt(1, "usecase", fixes=["layout:snap"]), _attempt(2, "class")])
    with pytest.raises(DecisionInputError, match="layout:snap"):
        decide(_import(tmp_path, [job]), GOLD)


def test_a_rejected_answer_never_passes_even_without_a_recorded_code(tmp_path: Path) -> None:
    job = _job(1, [_attempt(1, "usecase", outcome="rejected"), _attempt(2, "usecase"), _attempt(3, "class")])
    record = decide(_import(tmp_path, [job]), GOLD)
    assert _share(record, "lintPass", "beforeRepair", "all") == (1, 2)
    assert record["failureFamilies"][0]["family"] == "output:rejected"


def test_actions_name_dataset_slices() -> None:
    for name, actions in ACTIONS.items():
        for action in actions:
            assert action["kind"] in ("targeted-data", "runtime"), name
            if action["kind"] == "targeted-data":
                assert action["slice"]["task"] in ("usecase", "class", "edit", "repair"), name
            else:
                assert action["slice"] is None, name


def test_rate_shows_its_counts_and_handles_zero() -> None:
    assert rate(0, 0) == {"numerator": 0, "denominator": 0, "rate": None, "wilson95": None}
    share = rate(34, 46)
    assert share["rate"] == 0.7391
    assert share["wilson95"][0] < share["rate"] < share["wilson95"][1]  # 0.5974 < 0.7391 < 0.8440
    assert rate(46, 46)["wilson95"][1] == 1.0


# --- generation against gold ----------------------------------------------------------------------------------------

def test_generation_with_gold_and_final_ir_is_scored_with_w3_metrics(tmp_path: Path) -> None:
    requirements = SAMPLE_002["requirements"]
    final = [{"type": "usecase", "diagramId": "d1", "ir": SAMPLE_002["usecase"]}]
    job = _job(1, [_attempt(1, "usecase")], prompt=requirements, targets=["usecase"], finalIr=final,
               changeSet=[_change("added", "actor", a["name"]) for a in SAMPLE_002["usecase"]["actors"]]
               + [_change("added", "usecase", u["name"]) for u in SAMPLE_002["usecase"]["useCases"]]
               + [_change("added", "relation", r["type"]) for r in SAMPLE_002["usecase"]["relations"]]
               + [_change("added", "constraint", k["text"]) for k in SAMPLE_002["usecase"]["constraints"]])
    generation = decide(_import(tmp_path, [job]), GOLD)["generationVsGold"]
    assert (generation["goldMatched"], generation["withFinalIr"], generation["scored"]) == (1, 1, 1)
    usecase = generation["metrics"]["usecase"]
    assert usecase["diagrams"] == 1
    assert usecase["useCases"]["f1"] == usecase["actors"]["f1"] == usecase["useCaseRelationsTyped"]["f1"] == 1.0
    assert usecase["useCases"]["gold"] == len(SAMPLE_002["usecase"]["useCases"])
    assert generation["metrics"]["class"] is None
    with pytest.raises(DecisionInputError, match="no gold was given"):
        decide(_import(tmp_path / "b", [job]))
