from __future__ import annotations

import copy
import hashlib
import json
import os
import stat
from pathlib import Path
from typing import Any

import pytest

from uml_eval.product_classify import CATEGORIES, classify
from uml_eval.product_gold import GOLDEN_DIR, load_gold, prompt_sha256
from uml_eval.product_import import (
    AXES,
    ImportConflict,
    ReconciliationError,
    build,
    import_export,
    load_mock_sample,
    validate,
)

GOLD = load_gold(release=None)
MOCK = load_mock_sample()
SAMPLE_002 = json.loads((GOLDEN_DIR / "sample_002.json").read_text(encoding="utf-8"))

USECASE = {
    "schemaVersion": "1.2",
    "system": {"name": "Library"},
    "actors": [{"id": "a1", "name": "Member", "kind": "primary"}, {"id": "a2", "name": "Clerk", "kind": "primary"}],
    "useCases": [{"id": "uc1", "name": "Borrow Book", "description": "Borrow a copy."}],
    "relations": [{"id": "r1", "type": "association", "from": "a1", "to": "uc1"}],
    "constraints": [],
}


def _attempt(seq: int = 1, step: str = "usecase", attempt: int = 0, **extra: Any) -> dict[str, Any]:
    return {
        "seq": seq, "step": step, "attempt": attempt, "modelRequested": "uml-default", "modelActual": "uml-ollama",
        "outcome": "accepted", "errorCode": None, "lintErrors": [], "fixes": [], "latencyMs": 40000,
        "tokensIn": 3000, "tokensOut": 900, "cacheHit": False, "fallback": False, "costUsd": 0.0, **extra,
    }


def _job(n: int = 1, **extra: Any) -> dict[str, Any]:
    attempts = extra.pop("attempts", [_attempt()])
    job = {
        "exportVersion": 1,
        "jobId": f"00000000-0000-4000-8000-{n:012d}",
        "createdAt": f"2026-10-19T07:{n % 60:02d}:00+00:00",
        "startedAt": f"2026-10-19T07:{n % 60:02d}:01+00:00",
        "finishedAt": f"2026-10-19T07:{n % 60:02d}:40+00:00",
        "task": "generate",
        "status": "succeeded",
        "language": "en",
        "targets": ["usecase"],
        "promptVersion": "1.2.0",
        "requirementsSource": "prompt",
        "prompt": "A library lends books.",
        "promptHash": prompt_sha256("A library lends books."),
        "inputChars": 22,
        "pii": {"scrubbed": True, "storedRaw": False, "masked": {"email": 0, "url": 0, "phone": 0, "name": 0}},
        "userRef": "u1", "projectRef": "p1",
        "modelRequested": "uml-default",
        "modelsActual": ["uml-ollama"],
        "finalIr": None,
        "changeSet": [{"op": "added", "kind": "actor", "name": "Member", "ref": "a1", "diagram": "usecase",
                       "diagramId": "d1", "key": "k1"}],
        "warnings": None,
        "errorCode": None,
        "error": None,
        "attempts": attempts,
        "totals": {"attempts": len(attempts), "repairRounds": max((a["attempt"] for a in attempts), default=0),
                   "modelLatencyMs": 40000, "durationMs": 40000, "tokensIn": 3000, "tokensOut": 900,
                   "fallbackUsed": False, "cacheHits": 0},
    }
    job.update(extra)
    return job


def _edit(n: int, prompt: str, change_set: list[dict[str, Any]] | None, **extra: Any) -> dict[str, Any]:
    return _job(n, task="edit", targets=[], prompt=prompt, promptHash=prompt_sha256(prompt),
                requirementsSource="previous-job", changeSet=change_set,
                attempts=extra.pop("attempts", [_attempt(step="edit")]), **extra)


def _change(op: str, kind: str, name: str, ref: str = "x1", diagram: str = "usecase") -> dict[str, Any]:
    return {"op": op, "kind": kind, "name": name, "ref": ref, "diagram": diagram, "diagramId": "d1", "key": "k"}


def _failed(n: int, code: str | None, attempts: list[dict[str, Any]] | None = None, **error: Any) -> dict[str, Any]:
    return _job(n, status="failed", errorCode=code, changeSet=None,
                error={"code": code, "message": "x", **error} if code else None,
                attempts=attempts if attempts is not None else [_attempt(outcome="repair")])


def _classify(job: dict[str, Any]) -> dict[str, Any]:
    assert validate(job) == []
    return classify(job, GOLD, MOCK)


def _write(path: Path, lines: list[Any]) -> Path:
    path.write_text("".join((x if isinstance(x, str) else json.dumps(x)) + "\n" for x in lines), encoding="utf-8")
    return path


# --- validation -----------------------------------------------------------------------------------------------------

def test_a_clean_export_line_validates() -> None:
    assert validate(_job()) == []


@pytest.mark.parametrize(
    ("mutate", "reason"),
    [
        (lambda j: j.pop("finalIr"), "missing-field:finalIr"),
        (lambda j: j.update(exportVersion=2), "unsupported-export-version"),
        (lambda j: j.update(jobId="42"), "bad-field:jobId"),
        (lambda j: j.update(status="running"), "unfinished-job"),
        (lambda j: j.update(task="summarise"), "bad-field:task"),
        (lambda j: j.update(createdAt="yesterday"), "bad-field:createdAt"),
        (lambda j: j.update(promptHash="abc"), "bad-field:promptHash"),
        (lambda j: j.update(changeSet="added"), "bad-field:changeSet"),
        (lambda j: j.update(finalIr=[{"type": "usecase"}]), "bad-field:finalIr"),
        (lambda j: j.update(errorCode="internal"), "inconsistent:succeeded-with-error"),
        (lambda j: j["totals"].update(attempts=3), "inconsistent:totals-attempts"),
        (lambda j: j["attempts"][0].pop("latencyMs"), "bad-attempt:missing-field"),
        (lambda j: j["pii"].update(scrubbed=False), "pii:not-scrubbed"),
        (lambda j: j["pii"]["masked"].pop("name"), "pii:status-malformed"),
        (lambda j: j.update(prompt="Mail lan@example.com for access"), "pii:residual-email"),
        (lambda j: j.update(prompt="See https://intranet.example/spec"), "pii:residual-url"),
        (lambda j: j.update(warnings=[{"code": "x", "message": "call 0912 345 678"}]), "pii:residual-phone"),
    ],
)
def test_malformed_lines_are_quarantined_with_a_reason(mutate: Any, reason: str) -> None:
    job = _job()
    mutate(job)
    assert reason in validate(job)


def test_masked_placeholders_and_ids_are_not_taken_for_residual_pii() -> None:
    job = _job(prompt="Mail <email>, call <phone>, see <url>. Ref 4465cf6a-4d4b-4c1e-9d2a-1b2c3d4e5f60, year 2026.")
    assert validate(job) == []


# --- import ---------------------------------------------------------------------------------------------------------

def test_counts_reconcile_and_quarantine_never_copies_the_line(tmp_path: Path) -> None:
    leak = _job(3, prompt="call me at lan@example.com")
    export = _write(tmp_path / "jobs.jsonl", [
        _job(1), "", "{not json", leak, _job(1), [1, 2], _failed(4, "model-timeout"),
    ])
    result = import_export(export, tmp_path / "imports", gold=GOLD, mock_sample=MOCK, expect_jobs=6)

    counts = result.manifest["counts"]
    assert (counts["lines"], counts["blank"], counts["quarantined"], counts["processed"]) == (7, 1, 4, 2)
    assert counts["quarantineReasons"] == {
        "duplicate-job-id": 1, "invalid-json": 1, "not-object": 1, "pii:residual-email": 1,
    }
    for axis in [*AXES, "lintCode", "task", "status"]:
        assert sum(result.manifest["axes"][axis].values()) == counts["processed"], axis
    quarantine = (result.directory / "quarantine.jsonl").read_text(encoding="utf-8")
    assert "example.com" not in quarantine
    rows = [json.loads(line) for line in quarantine.splitlines()]
    assert [row["exportLine"] for row in rows] == [3, 4, 5, 6]
    assert rows[1]["jobId"] == leak["jobId"]
    assert rows[1]["sha256"] == hashlib.sha256(json.dumps(leak).encode("utf-8")).hexdigest()


def test_reimporting_the_same_export_is_a_no_op(tmp_path: Path) -> None:
    export = _write(tmp_path / "jobs.jsonl", [_job(1), _failed(2, "lint-unrecoverable")])
    first = import_export(export, tmp_path / "imports", gold=GOLD, mock_sample=MOCK)
    before = {p.name: p.read_bytes() for p in first.directory.iterdir()}
    renamed = export.rename(tmp_path / "other-name.jsonl")

    second = import_export(renamed, tmp_path / "imports", gold=GOLD, mock_sample=MOCK)

    assert (first.status, second.status) == ("imported", "unchanged")
    assert second.directory == first.directory
    assert {p.name: p.read_bytes() for p in second.directory.iterdir()} == before
    assert sorted(p.name for p in (tmp_path / "imports").iterdir()) == [first.import_id]
    assert all(not os.access(p, os.W_OK) for p in first.directory.iterdir())


def test_build_is_deterministic_and_line_order_independent_of_export_order(tmp_path: Path) -> None:
    a = _write(tmp_path / "a.jsonl", [_job(2), _job(1)])
    files = build(a, GOLD, MOCK)
    assert files == build(a, GOLD, MOCK)
    rows = [json.loads(line) for line in files["jobs.jsonl"].decode("utf-8").splitlines()]
    assert [row["exportLine"] for row in rows] == [2, 1]  # sorted by createdAt, line numbers kept


def test_an_import_directory_that_changed_underneath_is_refused(tmp_path: Path) -> None:
    export = _write(tmp_path / "jobs.jsonl", [_job(1)])
    first = import_export(export, tmp_path / "imports", gold=GOLD, mock_sample=MOCK)
    target = first.directory / "jobs.jsonl"
    os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
    target.write_text("tampered\n", encoding="utf-8")

    with pytest.raises(ImportConflict):
        import_export(export, tmp_path / "imports", gold=GOLD, mock_sample=MOCK)


def test_a_different_job_count_than_the_exporter_reported_fails_before_writing(tmp_path: Path) -> None:
    export = _write(tmp_path / "jobs.jsonl", [_job(1), _job(2)])
    with pytest.raises(ReconciliationError):
        import_export(export, tmp_path / "imports", gold=GOLD, mock_sample=MOCK, expect_jobs=3)
    assert not (tmp_path / "imports").exists()


def test_a_new_gold_gives_a_new_import_directory(tmp_path: Path) -> None:
    export = _write(tmp_path / "jobs.jsonl", [_job(1)])
    first = import_export(export, tmp_path / "imports", gold=GOLD, mock_sample=MOCK)
    other_gold = copy.deepcopy(GOLD)
    other_gold.sources["extra"] = "x"
    second = import_export(export, tmp_path / "imports", gold=other_gold, mock_sample=MOCK)
    assert second.status == "imported" and second.directory != first.directory


# --- categories -----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("job", "category", "phase", "lint_code"),
    [
        (_failed(1, "model-timeout", [_attempt(outcome="timeout")]), "timeout", "generate", "none"),
        (_failed(1, "job-timeout", []), "timeout", "pre-model", "none"),
        (_failed(1, "invalid-output", [_attempt(outcome="rejected", errorCode="output.prose")] * 2,
                 lintErrors=[{"code": "output.prose"}]), "schema", "generate", "none"),
        (_failed(1, "lint-unrecoverable", [_attempt(1, outcome="repair"), _attempt(2, attempt=1, outcome="repair")],
                 lintErrors=[{"code": "orphan-usecase"}, {"code": "orphan-usecase"}, {"code": "cycle"}]),
         "lint", "repair", "orphan-usecase"),
        (_failed(1, "lint-unrecoverable", lintErrors=[{"code": "schema"}]), "schema", "generate", "none"),
        (_failed(1, "model-error", [_attempt(1), _attempt(2, step="class", outcome="error")]),
         "model-error", "generate", "none"),
        (_failed(1, "document-changed", [_attempt(step="edit")]), "platform", "apply", "none"),
        # the edit came back unchanged: the model missed the instruction, nothing was written
        (_failed(1, "no-change", [_attempt(step="edit")]), "changeset-mismatch", "edit", "none"),
        (_failed(1, "quota-exceeded", []), "platform", "pre-model", "none"),
        (_failed(1, None), "unknown", "generate", "none"),
        (_failed(1, "something-new"), "unknown", "generate", "none"),
        (_job(1, status="cancelled", changeSet=None), "cancelled", "generate", "none"),
        (_job(1, attempts=[_attempt(fallback=True, modelActual="gemini")]), "fallback", "generate", "none"),
        (_job(1, warnings=[{"code": "orphan-usecase", "path": "", "message": "x"}]), "lint", "generate",
         "orphan-usecase"),
        (_job(1, attempts=[_attempt(1, outcome="repair"), _attempt(2, attempt=1)]), "ok", "repair", "none"),
        (_job(1), "ok", "generate", "none"),
    ],
)
def test_category_phase_and_lint_code(job: dict[str, Any], category: str, phase: str, lint_code: str) -> None:
    got = _classify(job)["classification"]
    assert (got["category"], got["phase"], got["lintCode"]) == (category, phase, lint_code)
    assert got["category"] in CATEGORIES


def test_fallback_wins_over_every_other_issue_of_a_succeeded_job() -> None:
    job = _edit(1, "Add a clerk.", [], attempts=[_attempt(step="edit", fallback=True)])
    got = _classify(job)["classification"]
    assert got["category"] == "fallback"
    assert "changeset-empty" in got["tags"]


# --- change set -----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("prompt", "change_set", "issues", "requested", "crud"),
    [
        ("Add a Clerk actor.", [_change("added", "actor", "Clerk")], [], "create", "create"),
        ("Add a Clerk actor.", [], ["changeset-empty"], "create", "none"),
        ("Add a Clerk actor.", None, ["changeset-missing"], "create", "none"),
        ("Add an Administrator actor.", [_change("updated", "constraint", "k")], ["changeset-op-mismatch"],
         "create", "update"),
        # asked to add, the model also dropped an actor and its association
        ("Add an Administrator actor.",
         [_change("added", "actor", "Administrator"), _change("deleted", "actor", "PaymentGateway"),
          _change("deleted", "relation", "association")],
         ["changeset-unrequested-delete"], "create", "mixed"),
        ("Add an Administrator actor.",
         [_change("added", "actor", "Administrator"), _change("deleted", "relation", "generalization")],
         ["changeset-unrequested-delete"], "create", "mixed"),
        ("Remove the Clerk actor.", [_change("deleted", "actor", "Clerk"), _change("deleted", "relation", "association")],
         [], "delete", "delete"),
        ("Rename Borrow Book to Lend Book", [_change("updated", "usecase", "Lend Book")], [], "update", "update"),
        ("Xoá tác nhân Thủ thư.", [_change("deleted", "actor", "Thủ thư")], [], "delete", "delete"),
        ("Thêm tác nhân Quản trị.", [_change("added", "actor", "Quản trị")], [], "create", "create"),
        ("[mock:rename] Đổi tên một phần tử.", [_change("updated", "usecase", "X")], [], "update", "update"),
        ("[mock:mixed] Thêm, đổi tên và xoá cùng lúc.",
         [_change("added", "actor", "Mock Auditor"), _change("deleted", "actor", "Mock Reviewer")], [], "mixed",
         "mixed"),
        ("Make it nicer.", [_change("updated", "usecase", "X")], [], "unknown", "update"),
    ],
)
def test_edit_change_sets_against_the_instruction(
    prompt: str, change_set: list[dict[str, Any]] | None, issues: list[str], requested: str, crud: str
) -> None:
    got = _classify(_edit(1, prompt, change_set))["classification"]
    assert got["changeSetIssues"] == issues
    assert (got["requestedCrud"], got["crud"]) == (requested, crud)
    assert got["category"] == ("changeset-mismatch" if issues else "ok")


def test_a_generate_renaming_the_placeholder_system_still_only_creates() -> None:
    change_set = [_change("added", "actor", "Member"), _change("updated", "system", "Library", ref="system")]
    assert _classify(_job(1, changeSet=change_set))["classification"]["crud"] == "create"
    assert _classify(_edit(2, "Rename the system.", change_set[1:]))["classification"]["crud"] == "update"


def test_change_set_is_checked_against_the_final_ir_by_name_not_by_ref() -> None:
    final_ir = [{"diagramId": "d1", "type": "usecase", "ir": USECASE}]
    # The change set's refs are the collaboration export's ids, which differ from those of the IR that was sent.
    ok = _edit(1, "Add a Clerk actor.", [_change("added", "actor", "Clerk", ref="a7")], finalIr=final_ir)
    assert _classify(ok)["classification"]["changeSetIssues"] == []
    missing = _edit(2, "Add a Clerk actor.", [_change("added", "actor", "Cashier", ref="a2")], finalIr=final_ir)
    assert _classify(missing)["classification"]["changeSetIssues"] == ["changeset-not-in-ir"]
    still = _edit(3, "Remove the Clerk actor.", [_change("deleted", "actor", "Clerk")], finalIr=final_ir)
    assert _classify(still)["classification"]["changeSetIssues"] == ["changeset-deleted-still-present"]


# --- origin and gold ------------------------------------------------------------------------------------------------

def test_origin_from_model_names_markers_and_the_mock_sample() -> None:
    assert _classify(_job(1, modelsActual=["stub"]))["origin"] == "stub"
    assert _classify(_job(1, modelsActual=["fake/uml"]))["origin"] == "test-double"
    assert _classify(_failed(1, "invalid-output") | {"prompt": "[mock:prose] anything"})["origin"] == "mock"
    assert _classify(_edit(1, "Add a reviewer.", [_change("added", "actor", "Mock Reviewer")]))["origin"] == "mock"
    assert MOCK is not None
    mock_ir = [{"diagramId": "d1", "type": kind, "ir": MOCK[kind]} for kind in ("usecase", "class")]
    assert _classify(_job(1, finalIr=mock_ir, changeSet=[]))["origin"] == "mock"
    added = [_change("added", "actor", a["name"]) for a in MOCK["usecase"]["actors"]] + [
        _change("added", "usecase", u["name"]) for u in MOCK["usecase"]["useCases"]]
    assert _classify(_job(1, changeSet=added))["origin"] == "mock"
    assert _classify(_job(1))["origin"] == "model"


def test_generate_matches_gold_by_prompt_hash_and_scores_the_written_diagrams() -> None:
    requirements = SAMPLE_002["requirements"]
    final_ir = [{"diagramId": "d1", "type": k, "ir": SAMPLE_002[k]} for k in ("usecase", "class")]
    job = _job(1, prompt=requirements, promptHash=prompt_sha256(requirements), finalIr=final_ir,
               targets=["usecase", "class"], changeSet=[])
    got = _classify(job)
    assert got["gold"]["match"] == "hash"
    assert got["gold"]["ids"][0] == "golden:sample_002"
    assert got["gold"]["scores"]["usecase"]["useCases"] == 1.0
    assert got["gold"]["scores"]["class"]["classes"] == 1.0
    assert got["classification"]["category"] == "ok"


def test_a_valid_diagram_far_from_gold_is_semantic() -> None:
    requirements = SAMPLE_002["requirements"]
    wrong = copy.deepcopy(SAMPLE_002["usecase"])
    for index, use_case in enumerate(wrong["useCases"]):
        use_case["name"] = f"Unrelated Thing {index}"
    job = _job(1, prompt=requirements, promptHash=prompt_sha256(requirements), changeSet=[],
               finalIr=[{"diagramId": "d1", "type": "usecase", "ir": wrong}])
    got = _classify(job)
    assert got["gold"]["belowFloor"] == ["usecase"]
    assert got["classification"]["category"] == "semantic"


def test_text_match_only_when_nothing_was_masked() -> None:
    requirements = SAMPLE_002["requirements"]
    spaced = "  " + requirements.replace(" ", "  ") + "  "
    plain = _job(1, prompt=spaced, promptHash="0" * 64)
    assert _classify(plain)["gold"]["match"] == "text"
    masked = _job(2, prompt=spaced, promptHash="0" * 64)
    masked["pii"]["masked"]["name"] = 1
    assert _classify(masked)["gold"]["match"] == "none"


def test_edit_instructions_match_release_records_and_take_their_op(tmp_path: Path) -> None:
    release = tmp_path / "release"
    release.mkdir()
    user = ("<requirements>\nA library.\n</requirements>\n<current_diagram>\n{}\n</current_diagram>\n"
            "<instruction>\nThe Clerk &amp; the Member: one actor only.\n</instruction>")
    (release / "test.jsonl").write_text(json.dumps({"messages": [
        {"role": "system", "content": "s"}, {"role": "user", "content": user},
        {"role": "assistant", "content": "{}"}]}) + "\n", encoding="utf-8")
    (release / "records.jsonl").write_text(json.dumps({
        "split": "test", "line": 1, "task": "edit", "op": "delete", "recordId": "edit_1", "sourceId": "s1",
        "family": "element", "diagram": "usecase"}) + "\n", encoding="utf-8")
    (release / "manifest.json").write_text('{"datasetVersion": "t"}', encoding="utf-8")
    gold = load_gold(release=release)

    # No verb of the instruction says delete: only the record's op does.
    job = _edit(1, "The Clerk & the Member: one actor only.", [_change("added", "actor", "Clerk")])
    got = classify(job, gold, MOCK)
    assert got["gold"]["match"] == "instruction"
    assert got["gold"]["ids"] == ["release:edit_1"]
    assert got["classification"]["requestedCrud"] == "delete"
    assert got["classification"]["changeSetIssues"] == ["changeset-op-mismatch"]
    assert gold.fingerprint != GOLD.fingerprint
