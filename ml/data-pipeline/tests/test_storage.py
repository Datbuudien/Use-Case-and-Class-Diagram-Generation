from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.storage import PipelineStore, single_writer_lock
from pipeline.types import AttemptRecord


def _attempt() -> AttemptRecord:
    return AttemptRecord(
        attemptId="attempt-1",
        jobId="job-1",
        parentId=None,
        task="requirements",
        role="requirements",
        provider="fake",
        modelId="model-a",
        modelVersion="fake/model-a",
        finishReason="STOP",
        promptHash="p",
        schemaHash=None,
        inputHash="i",
        outputHash="o",
        status="accepted_response",
        promptTokens=10,
        outputTokens=20,
        totalTokens=30,
        latencyMs=1,
        stateBefore="READY",
        stateAfter="READY",
        errors=[],
        retryReason=None,
        fallbackReason=None,
    )


def test_append_resume_and_manifest_are_idempotent(tmp_path: Path) -> None:
    store = PipelineStore(tmp_path)
    store.record_attempts([_attempt(), _attempt()])
    assert store.record_stage("job-1", "requirements", {"requirements": "A requirement."})
    assert not store.record_stage("job-1", "requirements", {"requirements": "Changed."})
    accepted = {
        "jobId": "job-1",
        "sample": {"domain": "domain", "size": "small", "style": "prose"},
        "provenance": {},
    }
    assert store.accept(accepted)
    assert not store.accept(accepted)
    assert store.is_completed("job-1")
    reloaded = PipelineStore(tmp_path)
    assert reloaded.is_completed("job-1")
    assert reloaded.get_stage("job-1", "requirements")["requirements"] == "A requirement."
    manifest = reloaded.build_manifest(registry_state=[])
    assert manifest["accepted"] == 1
    assert manifest["attempts"] == 1
    assert manifest["stages"] == 1
    assert manifest["distribution"]["model"] == {"model-a": 1}
    assert len((tmp_path / "samples.jsonl").read_text(encoding="utf-8").splitlines()) == 1
    assert len((tmp_path / "attempts.jsonl").read_text(encoding="utf-8").splitlines()) == 1
    checkpoint = json.loads((tmp_path / "checkpoint.json").read_text(encoding="utf-8"))
    assert checkpoint["completed"] == {"job-1": "accepted"}


def test_reject_stores_full_errors_and_resumes(tmp_path: Path) -> None:
    store = PipelineStore(tmp_path)
    record = {
        "jobId": "job-r",
        "sampleId": "sample_999",
        "seed": {},
        "code": "lint.failed",
        "errors": [
            {"code": "relation.missing_target", "path": "class.relations.0.to", "message": "missing target"},
            {"code": "class.duplicate_name", "path": "class.classes.1.name", "message": "duplicate"},
        ],
    }
    assert store.reject(record)
    assert not store.reject(record)
    persisted = json.loads((tmp_path / "rejects.jsonl").read_text(encoding="utf-8"))
    assert persisted["errors"] == record["errors"]
    assert PipelineStore(tmp_path).is_completed("job-r")


def test_paired_requirements_are_preflighted_and_never_overwritten(tmp_path: Path) -> None:
    source = PipelineStore(tmp_path / "source")
    target = PipelineStore(tmp_path / "target")
    source.record_stage("job-1", "requirements", {"requirements": "A system.", "modelId": "gemma"})
    assert target.import_requirements(source, ["job-1"]) == 1
    assert target.import_requirements(source, ["job-1"]) == 0
    assert target.get_stage("job-1", "requirements")["requirements"] == "A system."
    try:
        target.import_requirements(source, ["job-1", "job-missing"])
    except ValueError as error:
        assert "missing" in str(error)
    else:
        raise AssertionError("missing paired requirement must fail closed")
    assert len((target.output_dir / "stages.jsonl").read_text(encoding="utf-8").splitlines()) == 1


def test_credential_free_runtime_state_can_be_shared_between_outputs(tmp_path: Path) -> None:
    shared = tmp_path / "quota.json"
    first = PipelineStore(tmp_path / "first", runtime_state_path=shared)
    first.write_runtime_state({"version": 1, "models": {"model-a": {"dayRequests": 2}}})
    second = PipelineStore(tmp_path / "second", runtime_state_path=shared)
    assert second.read_runtime_state() == {"version": 1, "models": {"model-a": {"dayRequests": 2}}}


def test_live_quota_pool_allows_only_one_writer(tmp_path: Path) -> None:
    lock = tmp_path / "quota.lock"
    with single_writer_lock(lock):
        with pytest.raises(RuntimeError, match="another live pipeline"):
            with single_writer_lock(lock):
                pass
    with single_writer_lock(lock):
        pass
