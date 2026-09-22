"""Read-only, reproducible metrics for a pipeline run directory."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(f"{path}:{line_number}: invalid JSON") from error
        if not isinstance(record, dict):
            raise ValueError(f"{path}:{line_number}: expected a JSON object")
        records.append(record)
    return records


def _unique(records: list[dict[str, Any]], key: str, path: Path) -> set[str]:
    seen: set[str] = set()
    for line_number, record in enumerate(records, 1):
        value = record.get(key)
        if not isinstance(value, str) or not value:
            raise ValueError(f"{path}:{line_number}: missing {key}")
        if value in seen:
            raise ValueError(f"{path}:{line_number}: duplicate {key} {value}")
        seen.add(value)
    return seen


def _nonnegative_int(value: object, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"invalid {label}: expected a nonnegative integer")
    return value


def _repaired(record: dict[str, Any]) -> bool:
    provenance = record.get("provenance")
    if not isinstance(provenance, dict):
        raise ValueError("accepted sample has no provenance")
    flags = []
    for diagram_type in ("usecase", "class"):
        diagram = provenance.get(diagram_type)
        flag = diagram.get("repaired") if isinstance(diagram, dict) else None
        if flag not in ("true", "false"):
            raise ValueError(f"accepted sample has invalid {diagram_type}.repaired flag")
        flags.append(flag == "true")
    return any(flags)


def summarize_run(run_dir: Path) -> dict[str, Any]:
    """Summarize persisted JSONL without modifying files or contacting a provider.

    ``requirements.byJob`` contains SHA-256 of the UTF-8 requirement text. The
    aggregate fingerprint hashes sorted ``(jobId, text-hash)`` pairs so two
    controlled pilots can be compared without exposing their requirements.
    Model ``success`` means a provider returned ``accepted_response``; it does
    not mean that the resulting sample passed semantic validation.
    """

    if not run_dir.is_dir():
        raise ValueError(f"run directory does not exist: {run_dir}")
    paths = {name: run_dir / f"{name}.jsonl" for name in ("samples", "rejects", "attempts", "stages", "normalizations")}
    rows = {name: _read_jsonl(path) for name, path in paths.items()}
    sample_jobs = _unique(rows["samples"], "jobId", paths["samples"])
    reject_jobs = _unique(rows["rejects"], "jobId", paths["rejects"])
    _unique(rows["attempts"], "attemptId", paths["attempts"])
    _unique(rows["stages"], "stageId", paths["stages"])
    _unique(rows["normalizations"], "normalizationId", paths["normalizations"])
    if sample_jobs & reject_jobs:
        raise ValueError("a job appears in both samples and rejects")

    normalizations = {}
    for row in rows["normalizations"]:
        raw = row.get("rawOutput")
        normalized = row.get("normalizedDiagram")
        if not isinstance(raw, str) or not isinstance(normalized, dict):
            raise ValueError("normalization has no raw and normalized output")
        raw_hash = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        normalized_hash = hashlib.sha256(
            json.dumps(normalized, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        if row.get("rawOutputHash") != raw_hash or row.get("normalizedOutputHash") != normalized_hash:
            raise ValueError("normalization output hashes do not match")
        normalizations[row["normalizationId"]] = row

    requirement_hashes: dict[str, str] = {}
    for stage in rows["stages"]:
        job_id = stage.get("jobId")
        name = stage.get("stage")
        if not isinstance(job_id, str) or not job_id or not isinstance(name, str) or not name:
            raise ValueError("stage has no jobId or stage name")
        if stage["stageId"] != f"{job_id}:{name}":
            raise ValueError("stageId does not match jobId and stage")
        if name == "requirements":
            requirement = stage.get("requirements")
            if not isinstance(requirement, str) or not requirement:
                raise ValueError(f"requirements stage for {job_id} has no text")
            if job_id in requirement_hashes:
                raise ValueError(f"duplicate requirements stage for {job_id}")
            requirement_hashes[job_id] = hashlib.sha256(requirement.encode("utf-8")).hexdigest()

    first_pass = 0
    repaired = 0
    normalized_accepted = 0
    for record in rows["samples"]:
        sample = record.get("sample")
        if not isinstance(sample, dict):
            raise ValueError("accepted record has no sample")
        stage_hash = requirement_hashes.get(record["jobId"])
        if stage_hash is not None:
            requirement = sample.get("requirements")
            if not isinstance(requirement, str) or hashlib.sha256(requirement.encode("utf-8")).hexdigest() != stage_hash:
                raise ValueError(f"sample requirements differ from stage for {record['jobId']}")
        if _repaired(record):
            repaired += 1
        else:
            first_pass += 1
        normalized_diagram = False
        for kind in ("usecase", "class"):
            provenance = record["provenance"][kind]
            normalization_id = provenance.get("normalizationId")
            if provenance.get("idNormalized") == "true":
                row = normalizations.get(normalization_id)
                if row is None or row.get("jobId") != record["jobId"] or row.get("task") != kind:
                    raise ValueError(f"accepted {kind} has missing normalization lineage")
                normalized_diagram = True
            elif normalization_id is not None:
                raise ValueError(f"accepted {kind} has inconsistent normalization lineage")
        normalized_accepted += int(normalized_diagram)

    models: dict[str, dict[str, Any]] = {}
    totals = {"attempts": 0, "success": 0, "promptTokens": 0, "outputTokens": 0, "totalTokens": 0, "latencyMs": 0}
    for attempt in rows["attempts"]:
        model_id = attempt.get("modelId")
        status = attempt.get("status")
        job_id = attempt.get("jobId")
        if not all(isinstance(value, str) and value for value in (model_id, status, job_id)):
            raise ValueError("attempt has no modelId, status or jobId")
        bucket = models.setdefault(
            model_id,
            {"attempts": 0, "success": 0, "statuses": Counter(), "promptTokens": 0, "outputTokens": 0, "totalTokens": 0, "latencyMs": 0},
        )
        bucket["attempts"] += 1
        totals["attempts"] += 1
        if status == "accepted_response":
            bucket["success"] += 1
            totals["success"] += 1
        bucket["statuses"][status] += 1
        for field in ("promptTokens", "outputTokens", "totalTokens"):
            value = attempt.get(field)
            if value is not None:
                amount = _nonnegative_int(value, field)
                bucket[field] += amount
                totals[field] += amount
        latency = _nonnegative_int(attempt.get("latencyMs"), "latencyMs")
        bucket["latencyMs"] += latency
        totals["latencyMs"] += latency

    sorted_hashes = dict(sorted(requirement_hashes.items()))
    encoded = json.dumps(sorted_hashes, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return {
        "decided": len(sample_jobs) + len(reject_jobs),
        "accepted": len(sample_jobs),
        "rejected": len(reject_jobs),
        "firstPassAccepted": first_pass,
        "repairedAccepted": repaired,
        "normalizedAccepted": normalized_accepted,
        "normalizations": len(normalizations),
        "models": {key: {**value, "statuses": dict(sorted(value["statuses"].items()))} for key, value in sorted(models.items())},
        "totals": totals,
        "requirements": {
            "stages": len(requirement_hashes),
            "byJob": sorted_hashes,
            "pairedInputFingerprint": hashlib.sha256(encoded).hexdigest(),
        },
    }


__all__ = ["summarize_run"]
