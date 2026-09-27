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


def _versioned(root: Path, samples: dict[str, bytes], source_manifest: str | None = None) -> Path:
    rows = []
    for sample_id, payload in samples.items():
        target = root / "accepted" / f"{sample_id}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)
        rows.append({"sampleId": sample_id, "path": f"accepted/{sample_id}.json", "sha256": _sha(target)})
    manifest: dict[str, object] = {"count": len(rows), "samples": rows}
    if source_manifest is not None:
        manifest["sourceManifestSha256"] = source_manifest
    _json(root / "manifest.json", manifest)
    return root


def test_carried_adjudication_reuses_only_byte_identical_samples(tmp_path: Path) -> None:
    from pipeline.adjudication import build_carried_adjudication

    original = {sample_id: (V2 / "accepted" / f"{sample_id}.json").read_bytes() for sample_id in ("sample_101", "sample_102")}
    base = _versioned(tmp_path / "base", original)
    base_hashes = {row["sampleId"]: row["sha256"] for row in json.loads((base / "manifest.json").read_text(encoding="utf-8"))["samples"]}
    base_adjudication = tmp_path / "base-adjudication.json"
    _json(
        base_adjudication,
        {
            "sourceManifestSha256": _sha(base / "manifest.json"),
            "decisions": [
                {
                    "sampleId": sample_id,
                    "sampleSha256": base_hashes[sample_id],
                    "riskRequiredStrong": True,
                    "decision": decision,
                    "reason": "test",
                    "selectedVerdict": {"role": "strong", "modelId": "strong-a", "assessment": _verdict(sample_id, "x", "m")["assessment"]},
                }
                for sample_id, decision in (("sample_101", "accepted"), ("sample_102", "rejected"))
            ],
        },
    )
    repaired = json.loads(original["sample_102"])
    repaired["class"]["constraints"][0]["text"] += " Repaired."
    changed = dict(original, sample_102=(json.dumps(repaired, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    candidate = _versioned(tmp_path / "v3", changed, _sha(base / "manifest.json"))
    new_hash = _sha(candidate / "accepted" / "sample_102.json")

    empty = _evidence(tmp_path / "strong-empty", candidate, [], [])
    result = build_carried_adjudication(candidate, base, base_adjudication, empty, None, tmp_path / "a.json")
    assert result["finalAdjudication"] == {"accepted": 1, "rejected": 0, "unresolved": 1}
    assert result["unresolvedSampleIds"] == ["sample_102"]
    assert result["decisions"][0]["carriedFrom"]["adjudicationSha256"] == _sha(base_adjudication)

    stale = _evidence(tmp_path / "strong-stale", candidate, [_verdict("sample_102", base_hashes["sample_102"], "strong-a")], [])
    with pytest.raises(ValueError, match="sample hash drift"):
        build_carried_adjudication(candidate, base, base_adjudication, stale, None, tmp_path / "b.json")

    judged = _evidence(tmp_path / "strong", candidate, [_verdict("sample_102", new_hash, "strong-a")], [])
    result = build_carried_adjudication(candidate, base, base_adjudication, judged, None, tmp_path / "c.json")
    assert result["finalAdjudication"] == {"accepted": 2, "rejected": 0, "unresolved": 0}

    orphan = _versioned(tmp_path / "orphan", changed)
    with pytest.raises(ValueError, match="does not declare the base"):
        build_carried_adjudication(orphan, base, base_adjudication, judged, None, tmp_path / "d.json")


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
