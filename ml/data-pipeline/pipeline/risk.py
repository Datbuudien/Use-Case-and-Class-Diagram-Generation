"""Deterministic risk scoring used to route reviewed UML candidates."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

from .judging import load_candidates
from .storage import _atomic_json, _read_jsonl, _sha256

RISK_VERSION = "1.0.0"


def source_requires_secondary(
    sample: dict[str, Any], *, gate_repaired: bool = False, low_confidence: bool = False
) -> bool:
    """Shared structural-risk rule for v0 scoring and v1 P2 routing."""

    relation_count = len(sample["usecase"]["relations"]) + len(sample["class"]["relations"])
    constraint_count = len(sample["usecase"]["constraints"]) + len(sample["class"]["constraints"])
    return bool(
        sample["size"] == "large"
        or relation_count >= 20
        or constraint_count >= 20
        or gate_repaired
        or low_confidence
    )


def _stable(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text("".join(_stable(row) + "\n" for row in rows), encoding="utf-8", newline="\n")
    temporary.replace(path)


def score_candidates(dataset_dir: Path, screen_dir: Path, output_dir: Path) -> dict[str, Any]:
    candidates, source_manifest_hash = load_candidates(dataset_dir)
    manifest = json.loads((dataset_dir / "manifest.json").read_text(encoding="utf-8"))
    producers = {str(row["sampleId"]): str(row.get("producer", "unknown")) for row in manifest["samples"]}
    screen_manifest = json.loads((screen_dir / "manifest.json").read_text(encoding="utf-8"))
    if screen_manifest.get("sourceManifestSha256") != source_manifest_hash:
        raise ValueError("risk screen manifest source hash drift")
    verdict_metadata = screen_manifest.get("files", {}).get("verdicts.jsonl", {})
    if verdict_metadata.get("sha256") != _sha256(screen_dir / "verdicts.jsonl"):
        raise ValueError("risk screen verdict file hash drift")
    verdicts = _read_jsonl(screen_dir / "verdicts.jsonl")
    by_id = {str(row["sampleId"]): row for row in verdicts}
    expected_ids = {str(sample["id"]) for sample, _ in candidates}
    if set(by_id) != expected_ids:
        raise ValueError("risk scoring requires exactly one screen verdict for every candidate")
    source_hashes = {str(sample["id"]): digest for sample, digest in candidates}
    rows: list[dict[str, Any]] = []
    for sample, sample_hash in candidates:
        sample_id = str(sample["id"])
        verdict = by_id[sample_id]
        if verdict.get("sampleSha256") != sample_hash:
            raise ValueError(f"screen verdict hash drift: {sample_id}")
        raw = verdict.get("rawResponse")
        if not isinstance(raw, str) or verdict.get("responseSha256") != hashlib.sha256(raw.encode("utf-8")).hexdigest():
            raise ValueError(f"screen raw response hash drift: {sample_id}")
        scores = {key: int(value) for key, value in verdict["assessment"]["scores"].items()}
        usecase_relations = len(sample["usecase"]["relations"])
        class_relations = len(sample["class"]["relations"])
        usecase_constraints = len(sample["usecase"]["constraints"])
        class_constraints = len(sample["class"]["constraints"])
        relation_count = usecase_relations + class_relations
        constraint_count = usecase_constraints + class_constraints
        producer = producers.get(sample_id, "unknown")
        reasons: list[dict[str, Any]] = []

        def add(code: str, weight: int, detail: str) -> None:
            reasons.append({"code": code, "weight": weight, "detail": detail})

        if sample["size"] == "large":
            add("size.large", 3, "declared size is large")
        if relation_count >= 20:
            add("relations.high", 2, f"{relation_count} total relations")
        if constraint_count >= 20:
            add("constraints.high", 2, f"{constraint_count} total constraints")
        if "repair" in producer:
            add("origin.repaired", 3, f"producer={producer}")
        if verdict["decision"] == "rejected":
            add("judge.disagreement", 4, "screen judge rejected the candidate")
        if min(scores.values()) == 4:
            add("judge.borderline", 2, "at least one judge score is exactly 4")
        warning_count = len(verdict["assessment"]["warnings"])
        if warning_count:
            add("judge.warning", 1, f"{warning_count} judge warnings")
        total = sum(reason["weight"] for reason in reasons)
        requires_strong = any(
            reason["code"]
            in {
                "size.large",
                "relations.high",
                "constraints.high",
                "origin.repaired",
                "judge.disagreement",
                "judge.borderline",
            }
            for reason in reasons
        )
        level = "high" if requires_strong else ("borderline" if reasons else "ordinary")
        rows.append(
            {
                "sampleId": sample_id,
                "sampleSha256": source_hashes[sample_id],
                "riskVersion": RISK_VERSION,
                "score": total,
                "level": level,
                "requiresStrong": requires_strong,
                "producer": producer,
                "metrics": {
                    "usecaseRelations": usecase_relations,
                    "classRelations": class_relations,
                    "usecaseConstraints": usecase_constraints,
                    "classConstraints": class_constraints,
                    "screenMinScore": min(scores.values()),
                    "screenWarnings": warning_count,
                },
                "reasons": reasons,
            }
        )
    _write_jsonl(output_dir / "risk.jsonl", rows)
    levels = Counter(row["level"] for row in rows)
    reason_counts = Counter(reason["code"] for row in rows for reason in row["reasons"])
    manifest_out = {
        "riskVersion": RISK_VERSION,
        "sourceManifestSha256": source_manifest_hash,
        "screenManifestSha256": _sha256(screen_dir / "manifest.json"),
        "count": len(rows),
        "requiresStrong": sum(bool(row["requiresStrong"]) for row in rows),
        "levels": dict(sorted(levels.items())),
        "reasonCounts": dict(sorted(reason_counts.items())),
        "riskSha256": _sha256(output_dir / "risk.jsonl"),
    }
    _atomic_json(output_dir / "manifest.json", manifest_out)
    (output_dir / "report.md").write_text(
        "# Risk scoring report\n\n"
        f"- Version: {RISK_VERSION}\n"
        f"- Candidates: {len(rows)}\n"
        f"- Strong required: {manifest_out['requiresStrong']}\n"
        f"- Levels: {_stable(manifest_out['levels'])}\n"
        f"- Reasons: {_stable(manifest_out['reasonCounts'])}\n",
        encoding="utf-8",
        newline="\n",
    )
    return manifest_out


def strong_sample_ids(risk_dir: Path) -> set[str]:
    manifest = json.loads((risk_dir / "manifest.json").read_text(encoding="utf-8"))
    rows = _read_jsonl(risk_dir / "risk.jsonl")
    if manifest.get("riskSha256") != _sha256(risk_dir / "risk.jsonl"):
        raise ValueError("risk evidence hash drift")
    return {str(row["sampleId"]) for row in rows if row.get("requiresStrong") is True}


__all__ = ["RISK_VERSION", "score_candidates", "source_requires_secondary", "strong_sample_ids"]
