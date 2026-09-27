"""Fail-closed adjudication derived only from persisted judge evidence."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

from .judging import load_candidates, validate_fallback_evidence
from .risk import strong_sample_ids
from .storage import _atomic_json, _read_jsonl, _sha256

ADJUDICATION_VERSION = "1.0.0"


def _verify_evidence_manifest(path: Path, source_manifest_hash: str, role: str) -> str:
    manifest_path = path / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("sourceManifestSha256") != source_manifest_hash:
        raise ValueError(f"{role} manifest source hash drift")
    for filename, metadata in manifest.get("files", {}).items():
        file_path = path / str(filename)
        if not file_path.is_file() or metadata.get("sha256") != _sha256(file_path):
            raise ValueError(f"{role} evidence file hash drift: {filename}")
    return _sha256(manifest_path)


def _verdicts(path: Path, source_hashes: dict[str, str], role: str) -> dict[str, dict[str, Any]]:
    rows = _read_jsonl(path / "verdicts.jsonl") if (path / "verdicts.jsonl").exists() else []
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        sample_id = str(row.get("sampleId"))
        if sample_id not in source_hashes:
            raise ValueError(f"{role} contains unknown sample: {sample_id}")
        if row.get("sampleSha256") != source_hashes[sample_id]:
            raise ValueError(f"{role} sample hash drift: {sample_id}")
        raw = row.get("rawResponse")
        if not isinstance(raw, str) or row.get("responseSha256") != hashlib.sha256(raw.encode("utf-8")).hexdigest():
            raise ValueError(f"{role} raw response hash drift: {sample_id}")
        if sample_id in result:
            raise ValueError(f"{role} contains duplicate verdict: {sample_id}")
        result[sample_id] = row
    return result


def _selected(role: str, row: dict[str, Any]) -> dict[str, Any]:
    return {
        "role": role,
        "modelId": row["modelId"],
        "modelVersion": row.get("modelVersion"),
        "responseSha256": row["responseSha256"],
        "assessment": row["assessment"],
    }


def _consensus(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    left_scores = left["assessment"]["scores"]
    right_scores = right["assessment"]["scores"]
    scores = {key: min(int(left_scores[key]), int(right_scores[key])) for key in sorted(left_scores)}
    def merge(field: str) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        seen: set[str] = set()
        for issue in [*left["assessment"][field], *right["assessment"][field]]:
            key = json.dumps(issue, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            if key not in seen:
                seen.add(key)
                result.append(issue)
        return result

    warnings = merge("warnings")
    critical_issues = merge("criticalIssues")
    return {
        "role": "lite_consensus",
        "modelId": f"{left['modelId']}+{right['modelId']}",
        "modelVersion": None,
        "responseSha256": None,
        "assessment": {
            "sampleId": left["assessment"]["sampleId"],
            "scores": scores,
            "criticalIssues": critical_issues,
            "warnings": warnings,
        },
    }


def build_adjudication(
    dataset_dir: Path,
    primary_dir: Path,
    cross_dir: Path,
    risk_dir: Path,
    strong_dir: Path,
    fallback_dir: Path | None,
    output_path: Path,
) -> dict[str, Any]:
    candidates, source_manifest_hash = load_candidates(dataset_dir)
    source_hashes = {str(sample["id"]): digest for sample, digest in candidates}
    evidence = {
        "primary": _verify_evidence_manifest(primary_dir, source_manifest_hash, "primary"),
        "cross": _verify_evidence_manifest(cross_dir, source_manifest_hash, "cross"),
        "strong": _verify_evidence_manifest(strong_dir, source_manifest_hash, "strong"),
        "fallback": _verify_evidence_manifest(fallback_dir, source_manifest_hash, "fallback") if fallback_dir else None,
    }
    primary = _verdicts(primary_dir, source_hashes, "primary")
    if set(primary) != set(source_hashes):
        raise ValueError("primary screen must contain exactly one verdict per candidate")
    cross = _verdicts(cross_dir, source_hashes, "cross")
    strong = _verdicts(strong_dir, source_hashes, "strong")
    fallback = _verdicts(fallback_dir, source_hashes, "fallback") if fallback_dir else {}
    risk_manifest = json.loads((risk_dir / "manifest.json").read_text(encoding="utf-8"))
    if risk_manifest.get("sourceManifestSha256") != source_manifest_hash:
        raise ValueError("risk manifest source hash drift")
    risky = strong_sample_ids(risk_dir)
    # A fallback verdict is only decision evidence while strong review is still
    # unresolved. When strong capacity later returns, the strong verdict takes
    # precedence (and any disagreement below is fatal), so only fallback-only
    # samples must still prove an unresolved strong attempt.
    fallback_only = set(fallback) - set(strong)
    if fallback_only:
        validate_fallback_evidence(dataset_dir, strong_dir, fallback_only)

    decisions: list[dict[str, Any]] = []
    unresolved: list[str] = []
    for sample_id in sorted(source_hashes):
        first = primary[sample_id]
        chosen: dict[str, Any] | None = None
        reason: str
        if sample_id in risky or sample_id in strong or sample_id in fallback:
            if sample_id in strong:
                chosen = _selected("strong", strong[sample_id])
                reason = "risk-routed strong verdict"
                if sample_id in fallback and fallback[sample_id]["decision"] != strong[sample_id]["decision"]:
                    raise ValueError(f"contradictory strong/fallback verdicts: {sample_id}")
            elif sample_id in fallback:
                chosen = _selected("fallback", fallback[sample_id])
                reason = "strong attempts unresolved; validated fallback verdict"
            else:
                unresolved.append(sample_id)
                continue
        else:
            second = cross.get(sample_id)
            if second is None:
                unresolved.append(sample_id)
                continue
            if second["modelId"] == first["modelId"]:
                raise ValueError(f"ordinary cross-judge reused the primary model: {sample_id}")
            if first["decision"] != second["decision"]:
                unresolved.append(sample_id)
                continue
            chosen = _consensus(first, second)
            reason = "independent Lite consensus"
        decision = (
            strong[sample_id]["decision"]
            if chosen["role"] == "strong"
            else fallback[sample_id]["decision"]
            if chosen["role"] == "fallback"
            else first["decision"]
        )
        decisions.append(
            {
                "sampleId": sample_id,
                "sampleSha256": source_hashes[sample_id],
                "riskRequiredStrong": sample_id in risky,
                "decision": decision,
                "reason": reason,
                "selectedVerdict": chosen,
            }
        )

    counts = Counter(row["decision"] for row in decisions)
    final = {
        "accepted": counts["accepted"],
        "rejected": counts["rejected"],
        "unresolved": len(unresolved),
    }
    evidence["risk"] = _sha256(risk_dir / "manifest.json")
    result = {
        "adjudicationVersion": ADJUDICATION_VERSION,
        "sourceManifestSha256": source_manifest_hash,
        "evidenceManifestSha256": evidence,
        "decisions": decisions,
        "unresolvedSampleIds": unresolved,
        "finalAdjudication": final,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_json(output_path, result)
    return result


CARRIED_ADJUDICATION_VERSION = "1.0.0"


def build_carried_adjudication(
    dataset_dir: Path,
    base_dataset_dir: Path,
    base_adjudication_path: Path,
    strong_dir: Path,
    fallback_dir: Path | None,
    output_path: Path,
) -> dict[str, Any]:
    """Adjudicate a repaired candidate version without discarding evidence for unchanged files.

    A sample whose file hash is identical to the base version keeps the base decision. A changed
    (repaired) sample is always treated as risky and needs a strong verdict for the new hash, or a
    validated fallback after an unresolved strong attempt. Everything else stays unresolved.
    """

    candidates, source_manifest_hash = load_candidates(dataset_dir)
    base_candidates, base_manifest_hash = load_candidates(base_dataset_dir)
    manifest = json.loads((dataset_dir / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("sourceManifestSha256") != base_manifest_hash:
        raise ValueError("candidate manifest does not declare the base version as its source")
    base = json.loads(base_adjudication_path.read_text(encoding="utf-8"))
    if base.get("sourceManifestSha256") != base_manifest_hash:
        raise ValueError("base adjudication is bound to a different base manifest")
    base_hashes = {str(sample["id"]): digest for sample, digest in base_candidates}
    base_decisions = {str(row["sampleId"]): row for row in base.get("decisions", [])}
    for sample_id, row in base_decisions.items():
        if base_hashes.get(sample_id) != row.get("sampleSha256"):
            raise ValueError(f"base adjudication sample hash drift: {sample_id}")

    source_hashes = {str(sample["id"]): digest for sample, digest in candidates}
    evidence = {
        "strong": _verify_evidence_manifest(strong_dir, source_manifest_hash, "strong"),
        "fallback": _verify_evidence_manifest(fallback_dir, source_manifest_hash, "fallback") if fallback_dir else None,
        "baseAdjudication": _sha256(base_adjudication_path),
        "baseManifest": base_manifest_hash,
    }
    strong = _verdicts(strong_dir, source_hashes, "strong")
    fallback = _verdicts(fallback_dir, source_hashes, "fallback") if fallback_dir else {}
    fallback_only = set(fallback) - set(strong)
    if fallback_only:
        validate_fallback_evidence(dataset_dir, strong_dir, fallback_only)

    decisions: list[dict[str, Any]] = []
    unresolved: list[str] = []
    for sample_id in sorted(source_hashes):
        unchanged = base_hashes.get(sample_id) == source_hashes[sample_id]
        record: dict[str, Any] | None = None
        if sample_id in strong:
            if sample_id in fallback and fallback[sample_id]["decision"] != strong[sample_id]["decision"]:
                raise ValueError(f"contradictory strong/fallback verdicts: {sample_id}")
            record = {
                "riskRequiredStrong": True,
                "decision": strong[sample_id]["decision"],
                "reason": "strong verdict for this version",
                "selectedVerdict": _selected("strong", strong[sample_id]),
            }
        elif sample_id in fallback:
            record = {
                "riskRequiredStrong": True,
                "decision": fallback[sample_id]["decision"],
                "reason": "strong attempts unresolved; validated fallback verdict",
                "selectedVerdict": _selected("fallback", fallback[sample_id]),
            }
        elif unchanged and sample_id in base_decisions:
            carried = base_decisions[sample_id]
            record = {
                "riskRequiredStrong": bool(carried.get("riskRequiredStrong")),
                "decision": carried["decision"],
                "reason": "unchanged file; carried from base adjudication",
                "selectedVerdict": carried["selectedVerdict"],
                "carriedFrom": {"adjudicationSha256": evidence["baseAdjudication"], "reason": carried.get("reason")},
            }
        if record is None:
            unresolved.append(sample_id)
            continue
        decisions.append({"sampleId": sample_id, "sampleSha256": source_hashes[sample_id], **record})

    counts = Counter(row["decision"] for row in decisions)
    result = {
        "adjudicationVersion": CARRIED_ADJUDICATION_VERSION,
        "mode": "carried",
        "sourceManifestSha256": source_manifest_hash,
        "evidenceManifestSha256": evidence,
        "decisions": decisions,
        "unresolvedSampleIds": unresolved,
        "finalAdjudication": {"accepted": counts["accepted"], "rejected": counts["rejected"], "unresolved": len(unresolved)},
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_json(output_path, result)
    return result


__all__ = ["ADJUDICATION_VERSION", "CARRIED_ADJUDICATION_VERSION", "build_adjudication", "build_carried_adjudication"]
