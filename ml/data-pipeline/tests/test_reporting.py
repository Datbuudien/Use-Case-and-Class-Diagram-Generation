from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from pipeline.reporting import summarize_run
from pipeline.storage import PipelineStore


def _jsonl(path: Path, *records: dict[str, object]) -> None:
    path.write_text("".join(json.dumps(record) + "\n" for record in records), encoding="utf-8")


def _sample(job: str, requirement: str, *, repaired: bool = False) -> dict[str, object]:
    return {
        "jobId": job,
        "sample": {"requirements": requirement},
        "provenance": {
            "usecase": {"repaired": "false"},
            "class": {"repaired": "true" if repaired else "false"},
        },
    }


def _attempt(attempt_id: str, job: str, model: str, status: str, *, tokens: bool = True) -> dict[str, object]:
    return {
        "attemptId": attempt_id,
        "jobId": job,
        "modelId": model,
        "status": status,
        "promptTokens": 10 if tokens else None,
        "outputTokens": 5 if tokens else None,
        "totalTokens": 18 if tokens else None,
        "latencyMs": 100,
    }


def test_summary_is_read_only_and_reconciles_pilot_metrics(tmp_path: Path) -> None:
    _jsonl(tmp_path / "samples.jsonl", _sample("job-1", "First input."), _sample("job-2", "Second input.", repaired=True))
    _jsonl(tmp_path / "rejects.jsonl", {"jobId": "job-3", "code": "schema.validation"})
    _jsonl(
        tmp_path / "attempts.jsonl",
        _attempt("a1", "job-1", "lite-a", "accepted_response"),
        _attempt("a2", "job-2", "lite-a", "provider_error", tokens=False),
        _attempt("a3", "job-2", "lite-b", "accepted_response"),
    )
    _jsonl(
        tmp_path / "stages.jsonl",
        {"stageId": "job-1:requirements", "jobId": "job-1", "stage": "requirements", "requirements": "First input."},
        {"stageId": "job-2:requirements", "jobId": "job-2", "stage": "requirements", "requirements": "Second input."},
        {"stageId": "job-3:requirements", "jobId": "job-3", "stage": "requirements", "requirements": "Third input."},
        {"stageId": "job-1:usecase", "jobId": "job-1", "stage": "usecase", "diagram": {}},
    )
    before = {path.name: path.read_bytes() for path in tmp_path.iterdir()}

    summary = summarize_run(tmp_path)

    assert summary["decided"] == 3
    assert (summary["accepted"], summary["rejected"]) == (2, 1)
    assert (summary["firstPassAccepted"], summary["repairedAccepted"]) == (1, 1)
    assert summary["totals"] == {
        "attempts": 3,
        "success": 2,
        "promptTokens": 20,
        "outputTokens": 10,
        "totalTokens": 36,
        "latencyMs": 300,
    }
    assert summary["models"]["lite-a"] == {
        "attempts": 2,
        "success": 1,
        "statuses": {"accepted_response": 1, "provider_error": 1},
        "promptTokens": 10,
        "outputTokens": 5,
        "totalTokens": 18,
        "latencyMs": 200,
    }
    assert summary["models"]["lite-b"]["success"] == 1
    hashes = {f"job-{i}": hashlib.sha256(f"{name} input.".encode()).hexdigest() for i, name in enumerate(("First", "Second", "Third"), 1)}
    assert summary["requirements"]["stages"] == 3
    assert summary["requirements"]["byJob"] == hashes
    assert summary["requirements"]["pairedInputFingerprint"] == hashlib.sha256(
        json.dumps(hashes, separators=(",", ":")).encode()
    ).hexdigest()
    assert {path.name: path.read_bytes() for path in tmp_path.iterdir()} == before
    assert summarize_run(tmp_path) == summary


@pytest.mark.parametrize(
    ("filename", "content", "message"),
    [
        ("samples.jsonl", "{broken\n", "invalid JSON"),
        ("attempts.jsonl", "[]\n", "expected a JSON object"),
    ],
)
def test_corrupt_jsonl_fails_closed(tmp_path: Path, filename: str, content: str, message: str) -> None:
    (tmp_path / filename).write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        summarize_run(tmp_path)


def test_duplicate_ids_and_conflicting_outcomes_fail_closed(tmp_path: Path) -> None:
    _jsonl(tmp_path / "attempts.jsonl", _attempt("duplicate", "job-1", "lite", "accepted_response"), _attempt("duplicate", "job-1", "lite", "provider_error"))
    with pytest.raises(ValueError, match="duplicate attemptId"):
        summarize_run(tmp_path)
    _jsonl(tmp_path / "attempts.jsonl")
    _jsonl(tmp_path / "samples.jsonl", _sample("job-1", "First input."))
    _jsonl(tmp_path / "rejects.jsonl", {"jobId": "job-1"})
    with pytest.raises(ValueError, match="both samples and rejects"):
        summarize_run(tmp_path)


def test_mismatched_stage_and_invalid_provenance_fail_closed(tmp_path: Path) -> None:
    _jsonl(tmp_path / "samples.jsonl", _sample("job-1", "First input."))
    _jsonl(tmp_path / "stages.jsonl", {"stageId": "job-1:requirements", "jobId": "job-1", "stage": "requirements", "requirements": "Different input."})
    with pytest.raises(ValueError, match="differ from stage"):
        summarize_run(tmp_path)
    _jsonl(tmp_path / "stages.jsonl")
    _jsonl(tmp_path / "samples.jsonl", {"jobId": "job-1", "sample": {"requirements": "First input."}, "provenance": {}})
    with pytest.raises(ValueError, match="invalid usecase.repaired"):
        summarize_run(tmp_path)


def test_invalid_attempt_metrics_fail_closed(tmp_path: Path) -> None:
    bad = _attempt("a1", "job-1", "lite", "provider_error")
    bad["latencyMs"] = -1
    _jsonl(tmp_path / "attempts.jsonl", bad)
    with pytest.raises(ValueError, match="invalid latencyMs"):
        summarize_run(tmp_path)


def test_missing_run_directory_fails_closed(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="run directory does not exist"):
        summarize_run(tmp_path / "absent")


def test_normalization_lineage_is_counted_and_verified(tmp_path: Path) -> None:
    store = PipelineStore(tmp_path)
    normalization_id = store.record_normalization(
        job_id="job-1",
        task="usecase",
        raw_text='{"relations":[{"id":"bad1"}]}',
        normalized_diagram={"relations": [{"id": "r1"}]},
        changes=[{"path": "relations[0].id", "before": "bad1", "after": "r1"}],
        version="1.0.0",
    )
    accepted = _sample("job-1", "First input.")
    accepted["provenance"]["usecase"].update({"idNormalized": "true", "normalizationId": normalization_id})
    _jsonl(tmp_path / "samples.jsonl", accepted)
    summary = summarize_run(tmp_path)
    assert summary["normalizations"] == 1
    assert summary["normalizedAccepted"] == 1

    accepted["provenance"]["usecase"]["normalizationId"] = "missing"
    _jsonl(tmp_path / "samples.jsonl", accepted)
    with pytest.raises(ValueError, match="missing normalization lineage"):
        summarize_run(tmp_path)
