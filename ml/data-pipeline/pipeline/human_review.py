"""Human review packet and fail-closed validation of recorded human decisions."""

from __future__ import annotations

import csv
import hashlib
import json
import math
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from .judging import load_candidates
from .storage import _atomic_json, _read_jsonl, _sha256

REVIEW_VERSION = "1.0.0"
SAMPLE_DECISIONS = ("accept", "fix", "reject")
PAIR_DECISIONS = ("keep_both", "drop_left", "drop_right")
SAMPLE_FIELDS = (
    "sampleId",
    "domain",
    "size",
    "style",
    "reasons",
    "judgeDecision",
    "judgeModel",
    "judgeNotes",
    "decision",
    "reviewer",
    "reviewedAt",
    "notes",
)
PAIR_FIELDS = (
    "left",
    "right",
    "cosine",
    "jaccard",
    "decision",
    "reviewer",
    "reviewedAt",
    "notes",
)
PACKET_FILE = "packet.json"
SAMPLE_FILE = "sample_decisions.csv"
PAIR_FILE = "pair_decisions.csv"


def sampled_ids(sample_ids: list[str], seed: str, fraction: float) -> list[str]:
    """Deterministic random sample: lowest ``sha256(f"{seed}:{id}")`` first."""

    if not sample_ids:
        return []
    count = max(1, math.ceil(len(sample_ids) * fraction))
    ranked = sorted(sample_ids, key=lambda item: hashlib.sha256(f"{seed}:{item}".encode("utf-8")).hexdigest())
    return ranked[:count]


def _verify_manifest_files(directory: Path, manifest: dict[str, Any], label: str) -> None:
    for filename, metadata in manifest.get("files", {}).items():
        path = directory / str(filename)
        if not path.is_file() or metadata.get("sha256") != _sha256(path):
            raise ValueError(f"{label} evidence file hash drift: {filename}")


@dataclass(frozen=True)
class ReviewInputs:
    candidates: dict[str, dict[str, Any]]
    source_manifest_hash: str
    adjudication: dict[str, Any]
    adjudication_hash: str
    dedup_manifest: dict[str, Any]
    dedup_manifest_hash: str
    kept_ids: set[str]
    queue: list[dict[str, Any]]


def load_review_inputs(dataset_dir: Path, adjudication_path: Path, dedup_dir: Path) -> ReviewInputs:
    """Load and hash-check every artifact a human decision is bound to."""

    samples, source_manifest_hash = load_candidates(dataset_dir)
    candidates = {str(sample["id"]): sample for sample, _ in samples}
    adjudication = json.loads(adjudication_path.read_text(encoding="utf-8"))
    if adjudication.get("sourceManifestSha256") != source_manifest_hash:
        raise ValueError("adjudication source manifest hash drift")
    if adjudication.get("unresolvedSampleIds") or adjudication.get("finalAdjudication", {}).get("unresolved") != 0:
        raise ValueError("human review requires an adjudication with zero unresolved samples")
    decisions = adjudication.get("decisions")
    if not isinstance(decisions, list) or {str(row.get("sampleId")) for row in decisions} != set(candidates):
        raise ValueError("adjudication must contain exactly one decision per candidate")
    adjudication_hash = _sha256(adjudication_path)

    dedup_manifest_path = dedup_dir / "manifest.json"
    dedup_manifest = json.loads(dedup_manifest_path.read_text(encoding="utf-8"))
    if dedup_manifest.get("sourceManifestSha256") != source_manifest_hash:
        raise ValueError("dedup source manifest hash drift")
    if dedup_manifest.get("adjudicationSha256") != adjudication_hash:
        raise ValueError("dedup was not produced from this adjudication")
    _verify_manifest_files(dedup_dir, dedup_manifest, "dedup")
    selection = json.loads((dedup_dir / "selection.json").read_text(encoding="utf-8"))
    kept_ids = {str(value) for value in selection["keptSampleIds"]}
    queue = _read_jsonl(dedup_dir / "review_queue.jsonl")
    return ReviewInputs(
        candidates=candidates,
        source_manifest_hash=source_manifest_hash,
        adjudication=adjudication,
        adjudication_hash=adjudication_hash,
        dedup_manifest=dedup_manifest,
        dedup_manifest_hash=_sha256(dedup_manifest_path),
        kept_ids=kept_ids,
        queue=queue,
    )


def _judge_notes(extra_dirs: list[Path], source_hashes: dict[str, str]) -> dict[str, list[str]]:
    notes: dict[str, list[str]] = {}
    for directory in extra_dirs:
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        _verify_manifest_files(directory, manifest, f"judge notes {directory.name}")
        for row in _read_jsonl(directory / "verdicts.jsonl"):
            sample_id = str(row.get("sampleId"))
            if source_hashes.get(sample_id) != row.get("sampleSha256"):
                raise ValueError(f"judge notes hash drift: {directory.name}/{sample_id}")
            assessment = row["assessment"]
            for label, field in (("CRIT", "criticalIssues"), ("WARN", "warnings")):
                for issue in assessment[field]:
                    notes.setdefault(sample_id, []).append(
                        f"[{row['modelId']} {label} {issue['path']}] {issue['message']}"
                    )
    return notes


def build_review_packet(
    dataset_dir: Path,
    adjudication_path: Path,
    dedup_dir: Path,
    output_dir: Path,
    *,
    seed: str,
    fraction: float = 0.10,
    notes_dirs: list[Path] | None = None,
) -> dict[str, Any]:
    if not seed.strip():
        raise ValueError("review seed must not be blank")
    if not 0 < fraction <= 1:
        raise ValueError("review fraction must be in (0, 1]")
    for name in (SAMPLE_FILE, PAIR_FILE):
        if (output_dir / name).exists():
            raise ValueError(f"refusing to overwrite recorded human decisions: {name}")
    inputs = load_review_inputs(dataset_dir, adjudication_path, dedup_dir)
    decisions = {str(row["sampleId"]): row for row in inputs.adjudication["decisions"]}
    accepted = sorted(
        sample_id
        for sample_id, row in decisions.items()
        if row["decision"] == "accepted" and sample_id in inputs.kept_ids
    )
    random_ids = set(sampled_ids(accepted, seed, fraction))
    source_hashes = {sample_id: str(row["sampleSha256"]) for sample_id, row in decisions.items()}
    extra_notes = _judge_notes(notes_dirs or [], source_hashes)
    queued = {sample_id for row in inputs.queue for sample_id in (str(row["left"]), str(row["right"]))}

    required: list[dict[str, Any]] = []
    auto_eligible: list[str] = []
    for sample_id in accepted:
        row = decisions[sample_id]
        assessment = row["selectedVerdict"]["assessment"]
        reasons = []
        if row.get("riskRequiredStrong"):
            reasons.append("risk.high")
        if min(int(value) for value in assessment["scores"].values()) == 4 or assessment["warnings"]:
            reasons.append("judge.borderline")
        if sample_id in random_ids:
            reasons.append("sample.random")
        if sample_id in queued:
            reasons.append("dedup.queue")
        if not reasons:
            auto_eligible.append(sample_id)
            continue
        selected_notes = [
            f"[{row['selectedVerdict']['modelId']} {label} {issue['path']}] {issue['message']}"
            for label, field in (("CRIT", "criticalIssues"), ("WARN", "warnings"))
            for issue in assessment[field]
        ]
        sample = inputs.candidates[sample_id]
        required.append(
            {
                "sampleId": sample_id,
                "sampleSha256": row["sampleSha256"],
                "domain": sample["domain"],
                "size": sample["size"],
                "style": sample["style"],
                "reasons": reasons,
                "judgeDecision": row["decision"],
                "judgeModel": row["selectedVerdict"]["modelId"],
                "judgeNotes": selected_notes + extra_notes.get(sample_id, []),
            }
        )
    pairs = [
        {
            "left": str(row["left"]),
            "right": str(row["right"]),
            "cosine": row.get("cosine"),
            "jaccard": row.get("jaccard"),
        }
        for row in inputs.queue
        if str(row["left"]) in inputs.kept_ids and str(row["right"]) in inputs.kept_ids
    ]
    excluded = [
        {"sampleId": sample_id, "reason": f"adjudication {row['decision']}"}
        for sample_id, row in sorted(decisions.items())
        if row["decision"] != "accepted"
    ] + [
        {"sampleId": sample_id, "reason": "dedup removed"}
        for sample_id in sorted(set(decisions) - inputs.kept_ids)
        if decisions[sample_id]["decision"] == "accepted"
    ]

    output_dir.mkdir(parents=True, exist_ok=True)
    with (output_dir / SAMPLE_FILE).open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=SAMPLE_FIELDS)
        writer.writeheader()
        for row in required:
            writer.writerow(
                {
                    **{key: row[key] for key in ("sampleId", "domain", "size", "style", "judgeDecision", "judgeModel")},
                    "reasons": ";".join(row["reasons"]),
                    "judgeNotes": " | ".join(row["judgeNotes"]),
                    "decision": "",
                    "reviewer": "",
                    "reviewedAt": "",
                    "notes": "",
                }
            )
    with (output_dir / PAIR_FILE).open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=PAIR_FIELDS)
        writer.writeheader()
        for row in pairs:
            writer.writerow({**row, "decision": "", "reviewer": "", "reviewedAt": "", "notes": ""})
    packet = {
        "reviewVersion": REVIEW_VERSION,
        "seed": seed,
        "fraction": fraction,
        "sourceManifestSha256": inputs.source_manifest_hash,
        "adjudicationSha256": inputs.adjudication_hash,
        "dedupManifestSha256": inputs.dedup_manifest_hash,
        "randomSampleIds": sorted(random_ids),
        "requiredSamples": required,
        "pairs": pairs,
        "autoEligibleSampleIds": auto_eligible,
        "excluded": excluded,
        "sampleDecisions": sorted(SAMPLE_DECISIONS),
        "pairDecisions": sorted(PAIR_DECISIONS),
    }
    _atomic_json(output_dir / PACKET_FILE, packet)
    (output_dir / "README.md").write_text(
        "# Human review packet\n\n"
        f"- Required sample decisions: {len(required)} (`{SAMPLE_FILE}`)\n"
        f"- Required similarity-pair decisions: {len(pairs)} (`{PAIR_FILE}`)\n"
        f"- Deterministic random sample (seed `{seed}`, fraction {fraction}): {', '.join(sorted(random_ids)) or 'none'}\n"
        f"- Excluded before review: {len(excluded)}\n\n"
        "Fill `decision`, `reviewer` and `reviewedAt` (YYYY-MM-DD) in every row. Sample decisions are\n"
        "`accept`, `fix` or `reject`; `fix` and `reject` require `notes` naming the JSON paths at fault.\n"
        "Pair decisions are `keep_both`, `drop_left` or `drop_right`. Judge notes are machine hints only;\n"
        "the human decision is authoritative. Only `accept` samples can enter a released dataset version.\n",
        encoding="utf-8",
        newline="\n",
    )
    return packet


def _reviewed_at(value: str, label: str) -> str:
    text = value.strip()
    try:
        if len(text) == 10:
            date.fromisoformat(text)
        else:
            datetime.fromisoformat(text)
    except ValueError as error:
        raise ValueError(f"{label}: reviewedAt must be an ISO date") from error
    return text


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return [{key: (value or "").strip() for key, value in row.items()} for row in csv.DictReader(handle)]


@dataclass(frozen=True)
class ReviewDecisions:
    packet: dict[str, Any]
    samples: dict[str, dict[str, str]]
    pairs: dict[tuple[str, str], dict[str, str]]
    packet_sha256: str
    sample_file_sha256: str
    pair_file_sha256: str


def load_review_decisions(review_dir: Path) -> ReviewDecisions:
    """Fail unless every required sample and queued pair has a complete human decision."""

    packet_path = review_dir / PACKET_FILE
    packet = json.loads(packet_path.read_text(encoding="utf-8"))
    required = {str(row["sampleId"]) for row in packet["requiredSamples"]}
    samples: dict[str, dict[str, str]] = {}
    for row in _read_csv(review_dir / SAMPLE_FILE):
        sample_id = row.get("sampleId", "")
        if sample_id in samples:
            raise ValueError(f"duplicate human sample decision: {sample_id}")
        decision = row.get("decision", "").lower()
        if decision not in SAMPLE_DECISIONS:
            raise ValueError(f"{sample_id}: decision must be one of {', '.join(SAMPLE_DECISIONS)}")
        if not row.get("reviewer"):
            raise ValueError(f"{sample_id}: reviewer is required")
        _reviewed_at(row.get("reviewedAt", ""), sample_id)
        if decision != "accept" and not row.get("notes"):
            raise ValueError(f"{sample_id}: notes are required for {decision}")
        samples[sample_id] = {**row, "decision": decision}
    if set(samples) != required:
        missing = sorted(required - set(samples))
        extra = sorted(set(samples) - required)
        raise ValueError(f"human sample decisions do not match the packet; missing={missing} extra={extra}")

    expected_pairs = {(str(row["left"]), str(row["right"])) for row in packet["pairs"]}
    pairs: dict[tuple[str, str], dict[str, str]] = {}
    for row in _read_csv(review_dir / PAIR_FILE):
        key = (row.get("left", ""), row.get("right", ""))
        if key in pairs:
            raise ValueError(f"duplicate human pair decision: {key}")
        decision = row.get("decision", "").lower()
        if decision not in PAIR_DECISIONS:
            raise ValueError(f"{key}: decision must be one of {', '.join(PAIR_DECISIONS)}")
        if not row.get("reviewer"):
            raise ValueError(f"{key}: reviewer is required")
        _reviewed_at(row.get("reviewedAt", ""), f"{key}")
        pairs[key] = {**row, "decision": decision}
    if set(pairs) != expected_pairs:
        raise ValueError(
            "human pair decisions do not match the packet; "
            f"missing={sorted(expected_pairs - set(pairs))} extra={sorted(set(pairs) - expected_pairs)}"
        )
    return ReviewDecisions(
        packet=packet,
        samples=samples,
        pairs=pairs,
        packet_sha256=_sha256(packet_path),
        sample_file_sha256=_sha256(review_dir / SAMPLE_FILE),
        pair_file_sha256=_sha256(review_dir / PAIR_FILE),
    )


__all__ = [
    "PAIR_DECISIONS",
    "REVIEW_VERSION",
    "SAMPLE_DECISIONS",
    "ReviewDecisions",
    "ReviewInputs",
    "build_review_packet",
    "load_review_decisions",
    "load_review_inputs",
    "sampled_ids",
]
