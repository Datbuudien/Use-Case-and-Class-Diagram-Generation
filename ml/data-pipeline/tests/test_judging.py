from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from pipeline.config import load_registry
from pipeline.judging import JudgeAssessment, JudgeRunner, JudgeStore, build_judge_request, decide, load_candidates
from pipeline.provider import FakeProvider
from pipeline.router import ModelRegistry, ModelRouter

ROOT = Path(__file__).resolve().parents[3]
PACKAGE = ROOT / "ml" / "data-pipeline"
SCHEMA = ROOT / "ml" / "schema"


def _candidate_dir(path: Path) -> Path:
    accepted = path / "accepted"
    accepted.mkdir(parents=True)
    source = SCHEMA / "samples" / "sample_001.json"
    target = accepted / source.name
    target.write_bytes(source.read_bytes())
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    (path / "manifest.json").write_text(
        json.dumps(
            {
                "count": 1,
                "samples": [{"sampleId": "sample_001", "path": "accepted/sample_001.json", "sha256": digest}],
            }
        ),
        encoding="utf-8",
    )
    return path


def _runner(output: Path) -> JudgeRunner:
    config = load_registry(PACKAGE / "config" / "models.yaml")
    registry = ModelRegistry(config)
    router = ModelRouter(registry, {config.provider: FakeProvider()})
    return JudgeRunner(router, JudgeStore(output))


def test_judge_prompt_is_deterministic_and_contains_only_candidate_data(tmp_path: Path) -> None:
    candidates, _ = load_candidates(_candidate_dir(tmp_path / "source"))
    sample, digest = candidates[0]
    first = build_judge_request(sample, digest)
    second = build_judge_request(sample, digest)
    assert first == second
    assert first.task == "judge"
    assert first.temperature == 0
    assert first.response_schema is not None
    assert sample["requirements"] in first.messages[1]["content"]

    fallback = build_judge_request(sample, digest, structured_output=False)
    assert fallback.response_schema is None
    assert fallback.metadata["judgePromptVersion"] == "fallback-1.0.1"
    assert "Return exactly one JSON object" in fallback.messages[1]["content"]


def test_decision_is_deterministic_from_scores_and_critical_issues() -> None:
    base = {
        "sampleId": "sample_100",
        "scores": {
            "requirementsCoverage": 4,
            "semanticCorrectness": 4,
            "umlQuality": 4,
            "internalConsistency": 4,
            "datasetUsefulness": 4,
        },
        "criticalIssues": [],
        "warnings": [],
        "rationale": "Sound candidate.",
    }
    assert decide(JudgeAssessment.model_validate(base)) == "accepted"
    base["scores"]["umlQuality"] = 3
    assert decide(JudgeAssessment.model_validate(base)) == "rejected"


def test_judge_issue_paths_are_semantic_ir_paths() -> None:
    with pytest.raises(ValidationError, match="issue path must begin"):
        JudgeAssessment.model_validate(
            {
                "sampleId": "sample_100",
                "scores": {
                    "requirementsCoverage": 4,
                    "semanticCorrectness": 4,
                    "umlQuality": 4,
                    "internalConsistency": 4,
                    "datasetUsefulness": 4,
                },
                "criticalIssues": [
                    {"code": "dataset_quality", "path": "layout.x", "message": "Layout is outside the IR."}
                ],
                "warnings": [],
                "rationale": "Invalid path.",
            }
        )


def test_fake_judge_is_auditable_and_resume_safe(tmp_path: Path) -> None:
    source = _candidate_dir(tmp_path / "source")
    output = tmp_path / "judge"
    runner = _runner(output)
    first = asyncio.run(runner.run(source))
    assert first.as_dict() == {
        "requested": 1,
        "accepted": 1,
        "rejected": 0,
        "failed": 0,
        "skipped": 0,
        "blocker": None,
    }
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["judged"] == 1
    assert manifest["accepted"] == 1
    assert manifest["decisionRule"] == "accept iff criticalIssues is empty and every score is >= 4"
    assert len((output / "attempts.jsonl").read_text(encoding="utf-8").splitlines()) == 1
    verdict = json.loads((output / "verdicts.jsonl").read_text(encoding="utf-8"))
    assert json.loads(verdict["rawResponse"])["sampleId"] == "sample_001"
    invocations = [
        json.loads(line)
        for line in (output / "invocations.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert [row["status"] for row in invocations] == ["started", "completed"]

    second = asyncio.run(_runner(output).run(source))
    assert second.skipped == 1
    assert second.accepted == 0
    assert len((output / "verdicts.jsonl").read_text(encoding="utf-8").splitlines()) == 1


def test_candidate_hash_drift_fails_closed(tmp_path: Path) -> None:
    source = _candidate_dir(tmp_path / "source")
    candidate = source / "accepted" / "sample_001.json"
    candidate.write_text(candidate.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    try:
        load_candidates(source)
    except ValueError as error:
        assert "hash drift" in str(error)
    else:
        raise AssertionError("hash drift must be rejected")


def test_reviewed_judge_evidence_and_rollup_are_consistent() -> None:
    root = PACKAGE / "manual" / "reviewed-100-149"
    rollup = json.loads((root / "adjudication.json").read_text(encoding="utf-8"))
    source = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    source_hashes = {row["sampleId"]: row["sha256"] for row in source["samples"]}

    manifests = {
        "screen": root / "judge-v1" / "manifest.json",
        "crossJudge": root / "judge-cross-v1" / "manifest.json",
        "strongAdjudication": root / "judge-strong-v1" / "manifest.json",
        "textFallbackAdjudication": root / "judge-fallback-v1" / "manifest.json",
    }
    for name, path in manifests.items():
        assert hashlib.sha256(path.read_bytes()).hexdigest() == rollup[name]["manifestSha256"]

    screen = [json.loads(line) for line in (root / "judge-v1" / "verdicts.jsonl").read_text(encoding="utf-8").splitlines()]
    cross = [json.loads(line) for line in (root / "judge-cross-v1" / "verdicts.jsonl").read_text(encoding="utf-8").splitlines()]
    strong_attempts = [
        json.loads(line)
        for line in (root / "judge-strong-v1" / "attempts.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    strong = [
        json.loads(line)
        for line in (root / "judge-strong-v1" / "verdicts.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    fallback = [
        json.loads(line)
        for line in (root / "judge-fallback-v1" / "verdicts.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert len(screen) == len({row["sampleId"] for row in screen}) == 50
    assert all(row["sampleSha256"] == source_hashes[row["sampleId"]] for row in screen + cross)
    rejected = {row["sampleId"] for row in screen if row["decision"] == "rejected"}
    assert rejected == set(rollup["initiallyDisputed"])
    assert {row["sampleId"] for row in cross} == rejected
    assert all(row["decision"] == "accepted" for row in cross)
    assert len(strong_attempts) == rollup["strongAdjudication"]["attempts"] == 29
    assert {row["sampleId"] for row in strong} == {"sample_101", "sample_122"}
    assert {row["sampleId"] for row in fallback} == rejected - {"sample_101", "sample_122"}
    assert all(row["decision"] == "accepted" for row in strong + fallback)
    assert rollup["remainingDisputed"] == []
    assert rollup["finalAdjudication"] == {"accepted": 50, "rejected": 0, "unresolved": 0}
    assert rollup["promotionReady"] is False
