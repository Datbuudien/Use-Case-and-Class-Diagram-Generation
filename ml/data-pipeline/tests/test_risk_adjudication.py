from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from pipeline.adjudication import build_adjudication
from pipeline.judging import load_candidates, validate_fallback_evidence
from pipeline.risk import score_candidates

ROOT = Path(__file__).resolve().parents[3]
PACKAGE = ROOT / "ml" / "data-pipeline"
V2 = PACKAGE / "manual" / "reviewed-100-149-v2"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def _jsonl(path: Path, rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n" for row in rows),
        encoding="utf-8",
        newline="\n",
    )


def _verdict(sample_id: str, sample_hash: str, model: str, decision: str = "accepted") -> dict[str, object]:
    assessment = {
        "sampleId": sample_id,
        "scores": {
            "requirementsCoverage": 5,
            "umlSemantics": 5,
            "businessConsistency": 5,
            "minimality": 5,
            "traceability": 5,
        },
        "criticalIssues": [],
        "warnings": [],
    }
    raw_response = json.dumps(assessment, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {
        "sampleId": sample_id,
        "sampleSha256": sample_hash,
        "modelId": model,
        "modelVersion": "test",
        "decision": decision,
        "responseSha256": hashlib.sha256(raw_response.encode("utf-8")).hexdigest(),
        "rawResponse": raw_response,
        "assessment": assessment,
    }


def _dataset(tmp_path: Path) -> tuple[Path, str]:
    source = V2 / "accepted" / "sample_101.json"
    dataset = tmp_path / "dataset"
    target = dataset / "accepted" / source.name
    target.parent.mkdir(parents=True)
    target.write_bytes(source.read_bytes())
    digest = _sha(target)
    _json(
        dataset / "manifest.json",
        {
            "count": 1,
            "samples": [
                {
                    "sampleId": "sample_101",
                    "path": "accepted/sample_101.json",
                    "sha256": digest,
                    "producer": "independent-test-producer",
                }
            ],
        },
    )
    return dataset, digest


def test_risk_and_ordinary_cross_adjudication_are_derived(tmp_path: Path) -> None:
    dataset, digest = _dataset(tmp_path)
    primary = tmp_path / "primary"
    cross = tmp_path / "cross"
    strong = tmp_path / "strong"
    for directory, rows in (
        (primary, [_verdict("sample_101", digest, "lite-a")]),
        (cross, [_verdict("sample_101", digest, "lite-b")]),
        (strong, []),
    ):
        _jsonl(directory / "verdicts.jsonl", rows)
        _jsonl(directory / "attempts.jsonl", [])
        _json(
            directory / "manifest.json",
            {
                "count": len(rows),
                "sourceManifestSha256": _sha(dataset / "manifest.json"),
                "files": {
                    "verdicts.jsonl": {"sha256": _sha(directory / "verdicts.jsonl")},
                    "attempts.jsonl": {"sha256": _sha(directory / "attempts.jsonl")},
                },
            },
        )
    risk = tmp_path / "risk"
    risk_manifest = score_candidates(dataset, primary, risk)
    assert risk_manifest["requiresStrong"] == 0

    output = tmp_path / "adjudication.json"
    result = build_adjudication(dataset, primary, cross, risk, strong, None, output)
    assert result["finalAdjudication"] == {"accepted": 1, "rejected": 0, "unresolved": 0}
    assert result["decisions"][0]["selectedVerdict"]["role"] == "lite_consensus"


def _evidence(directory: Path, dataset: Path, verdicts: list[dict[str, object]], attempts: list[dict[str, object]]) -> Path:
    _jsonl(directory / "verdicts.jsonl", verdicts)
    _jsonl(directory / "attempts.jsonl", attempts)
    _json(
        directory / "manifest.json",
        {
            "sourceManifestSha256": _sha(dataset / "manifest.json"),
            "files": {name: {"sha256": _sha(directory / name)} for name in ("verdicts.jsonl", "attempts.jsonl")},
        },
    )
    return directory


def test_later_strong_verdict_supersedes_an_agreeing_fallback(tmp_path: Path) -> None:
    dataset, digest = _dataset(tmp_path)
    primary = _evidence(tmp_path / "primary", dataset, [_verdict("sample_101", digest, "lite-a")], [])
    cross = _evidence(tmp_path / "cross", dataset, [_verdict("sample_101", digest, "lite-b")], [])
    attempt = {"jobId": f"judge:sample_101:{digest[:16]}", "status": "provider_error"}
    strong = _evidence(tmp_path / "strong", dataset, [_verdict("sample_101", digest, "strong-a")], [attempt])
    risk = tmp_path / "risk"
    score_candidates(dataset, primary, risk)

    agreeing = _evidence(tmp_path / "fallback", dataset, [_verdict("sample_101", digest, "gemma")], [])
    result = build_adjudication(dataset, primary, cross, risk, strong, agreeing, tmp_path / "a.json")
    assert result["decisions"][0]["selectedVerdict"]["role"] == "strong"
    assert result["finalAdjudication"] == {"accepted": 1, "rejected": 0, "unresolved": 0}

    contrary = _evidence(tmp_path / "fallback-rejected", dataset, [_verdict("sample_101", digest, "gemma", "rejected")], [])
    with pytest.raises(ValueError, match="contradictory strong/fallback"):
        build_adjudication(dataset, primary, cross, risk, strong, contrary, tmp_path / "b.json")

    no_strong = _evidence(tmp_path / "strong-empty", dataset, [], [])
    with pytest.raises(ValueError, match="unresolved strong attempts"):
        build_adjudication(dataset, primary, cross, risk, no_strong, agreeing, tmp_path / "c.json")


def test_corrected_v2_is_deterministic_and_requirements_are_immutable() -> None:
    script = V2 / "repair_reviewed_v2.py"
    completed = subprocess.run(
        [sys.executable, "-B", str(script), "--check"],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    manifest = json.loads((V2 / "manifest.json").read_text(encoding="utf-8"))
    ledger = [json.loads(line) for line in (V2 / "repair_ledger.jsonl").read_text(encoding="utf-8").splitlines()]
    assert manifest["count"] == len(ledger) == 50
    assert all(row["requirementsSha256"] for row in ledger)
    assert all(row["reviewer"] == "codex" for row in ledger)


def test_final_v2_judge_evidence_is_hash_bound_and_fail_closed(tmp_path: Path) -> None:
    candidates, source_manifest_hash = load_candidates(V2)
    source_hashes = {str(sample["id"]): digest for sample, digest in candidates}
    directories = {
        "primary": V2 / "judge-screen-3.5-final",
        "cross": V2 / "judge-screen-3.1-final",
        "strong": V2 / "judge-strong-final",
        "fallback": V2 / "judge-fallback-final",
    }
    verdict_sets: dict[str, set[str]] = {}
    for role, directory in directories.items():
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        assert manifest["sourceManifestSha256"] == source_manifest_hash
        for filename, metadata in manifest["files"].items():
            assert _sha(directory / filename) == metadata["sha256"]
        rows = [json.loads(line) for line in (directory / "verdicts.jsonl").read_text(encoding="utf-8").splitlines()]
        verdict_sets[role] = {str(row["sampleId"]) for row in rows}
        for row in rows:
            assert row["sampleSha256"] == source_hashes[row["sampleId"]]
            assert hashlib.sha256(row["rawResponse"].encode("utf-8")).hexdigest() == row["responseSha256"]
    assert verdict_sets["primary"] == verdict_sets["cross"] == set(source_hashes)
    assert verdict_sets["strong"] and verdict_sets["strong"] <= set(source_hashes)
    fallback_only = verdict_sets["fallback"] - verdict_sets["strong"]
    if fallback_only:
        validate_fallback_evidence(V2, directories["strong"], fallback_only)
    with pytest.raises(ValueError, match="unresolved strong attempts"):
        validate_fallback_evidence(V2, directories["strong"], {min(verdict_sets["strong"])})

    rebuilt = build_adjudication(
        V2,
        directories["primary"],
        directories["cross"],
        V2 / "risk-final",
        directories["strong"],
        directories["fallback"],
        tmp_path / "adjudication.json",
    )
    stored = json.loads((V2 / "adjudication.json").read_text(encoding="utf-8"))
    assert rebuilt == stored
    final = stored["finalAdjudication"]
    assert final["accepted"] + final["rejected"] + final["unresolved"] == len(source_hashes)
    assert final["unresolved"] == len(stored["unresolvedSampleIds"])
    decided = {row["sampleId"] for row in stored["decisions"]}
    assert decided | set(stored["unresolvedSampleIds"]) == set(source_hashes)
    assert decided <= verdict_sets["strong"] | verdict_sets["fallback"]
