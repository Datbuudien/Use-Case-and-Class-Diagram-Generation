"""Immutable, human-gated dataset versions with byte-identical SFT prompts."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from uml_schema import PROMPT_VERSION, SCHEMA_VERSION
from uml_schema.prompts import build_class_messages, build_usecase_messages

from .fewshot import DiagramType, _canonical
from .human_review import load_review_decisions, load_review_inputs
from .storage import _atomic_json, _sha256
from .validation import parse_diagram, validate_sample

RELEASE_VERSION = "1.1.0"
# "ai-delegated" records that the project owner delegated the PLAN §8.2 [7] review to an AI reviewer;
# it must never be presented as a human review.
REVIEW_KINDS = ("human", "ai-delegated")
_VERSION_PATTERN = re.compile(r"^[a-z0-9][a-z0-9.-]{1,63}$")


def _stable(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _hash(value: object) -> str:
    text = value if isinstance(value, str) else _stable(value)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text("".join(_stable(row) + "\n" for row in rows), encoding="utf-8", newline="\n")


class _Groups:
    def __init__(self, values: list[str]) -> None:
        self.parent = {value: value for value in values}

    def find(self, value: str) -> str:
        while self.parent[value] != value:
            self.parent[value] = self.parent[self.parent[value]]
            value = self.parent[value]
        return value

    def union(self, left: str, right: str) -> None:
        a, b = self.find(left), self.find(right)
        if a != b:
            self.parent[max(a, b)] = min(a, b)


def assign_splits(
    sample_ids: list[str],
    linked_pairs: list[tuple[str, str]],
    *,
    validation_fraction: float,
    seed: str,
) -> dict[str, str]:
    """Deterministically split whole similarity groups so variants never straddle splits."""

    groups = _Groups(sorted(sample_ids))
    for left, right in linked_pairs:
        if left in groups.parent and right in groups.parent:
            groups.union(left, right)
    members: dict[str, list[str]] = {}
    for sample_id in sorted(sample_ids):
        members.setdefault(groups.find(sample_id), []).append(sample_id)
    ordered = sorted(members.values(), key=lambda group: hashlib.sha256(f"{seed}:{group[0]}".encode("utf-8")).hexdigest())
    target = round(len(sample_ids) * validation_fraction)
    splits: dict[str, str] = {}
    validation = 0
    for group in ordered:
        split = "validation" if validation + len(group) <= target and validation < target else "train"
        if split == "validation":
            validation += len(group)
        for sample_id in group:
            splits[sample_id] = split
    return splits


def _messages(prompt: list[dict[str, str]], target: str) -> list[dict[str, str]]:
    return [dict(message) for message in prompt] + [{"role": "assistant", "content": target}]


def build_release(
    dataset_dir: Path,
    adjudication_path: Path,
    dedup_dir: Path,
    review_dir: Path,
    output_dir: Path,
    *,
    version: str,
    validation_fraction: float,
    seed: str,
    review_kind: str,
) -> dict[str, Any]:
    if review_kind not in REVIEW_KINDS:
        raise ValueError(f"review kind must be one of {', '.join(REVIEW_KINDS)}")
    if not _VERSION_PATTERN.fullmatch(version):
        raise ValueError("version must be lowercase letters, digits, dots or hyphens")
    if not 0 <= validation_fraction < 0.5:
        raise ValueError("validation fraction must be in [0, 0.5)")
    if not seed.strip():
        raise ValueError("split seed must not be blank")
    if output_dir.exists():
        raise ValueError(f"dataset versions are immutable; output already exists: {output_dir}")

    inputs = load_review_inputs(dataset_dir, adjudication_path, dedup_dir)
    review = load_review_decisions(review_dir)
    packet = review.packet
    for field, actual in (
        ("sourceManifestSha256", inputs.source_manifest_hash),
        ("adjudicationSha256", inputs.adjudication_hash),
        ("dedupManifestSha256", inputs.dedup_manifest_hash),
    ):
        if packet.get(field) != actual:
            raise ValueError(f"human review packet is bound to a different artifact: {field}")

    decisions = {str(row["sampleId"]): row for row in inputs.adjudication["decisions"]}
    required = {str(row["sampleId"]) for row in packet["requiredSamples"]}
    dropped: dict[str, str] = {}
    for (left, right), row in review.pairs.items():
        if row["decision"] == "drop_left":
            dropped[left] = f"review dropped in favour of {right}"
        elif row["decision"] == "drop_right":
            dropped[right] = f"review dropped in favour of {left}"

    included: list[str] = []
    excluded: list[dict[str, str]] = []
    for sample_id in sorted(inputs.candidates):
        reason = None
        if decisions[sample_id]["decision"] != "accepted":
            reason = f"adjudication {decisions[sample_id]['decision']}"
        elif sample_id not in inputs.kept_ids:
            reason = "dedup removed"
        elif sample_id in required and review.samples[sample_id]["decision"] != "accept":
            reason = f"review {review.samples[sample_id]['decision']}"
        elif sample_id in dropped:
            reason = dropped[sample_id]
        if reason is None:
            included.append(sample_id)
        else:
            excluded.append({"sampleId": sample_id, "reason": reason})
    if not included:
        raise ValueError("no sample passed every automatic and human gate")

    linked = [
        (left, right)
        for (left, right), row in review.pairs.items()
        if row["decision"] == "keep_both"
    ]
    splits = assign_splits(included, linked, validation_fraction=validation_fraction, seed=seed)

    rows: dict[str, list[dict[str, Any]]] = {"train": [], "validation": []}
    records: list[dict[str, Any]] = []
    samples_out: list[dict[str, Any]] = []
    for sample_id in included:
        sample = validate_sample(inputs.candidates[sample_id])
        if sample != inputs.candidates[sample_id]:
            raise ValueError(f"{sample_id}: candidate is not canonical")
        split = splits[sample_id]
        tasks: tuple[tuple[DiagramType, list[dict[str, str]], dict[str, Any]], ...] = (
            ("usecase", build_usecase_messages(sample["requirements"]), sample["usecase"]),
            ("class", build_class_messages(sample["requirements"], sample["usecase"]), sample["class"]),
        )
        for task, prompt, diagram in tasks:
            target = _canonical(diagram, task)
            if parse_diagram(target, task).value != diagram:
                raise ValueError(f"{sample_id}/{task}: training target does not round-trip")
            messages = _messages(prompt, target)
            records.append(
                {
                    "sampleId": sample_id,
                    "sampleSha256": decisions[sample_id]["sampleSha256"],
                    "task": task,
                    "split": split,
                    "line": len(rows[split]) + 1,
                    "promptSha256": _hash(prompt),
                    "targetSha256": _hash(target),
                    "reviewed": sample_id in required,
                    "judgeModel": decisions[sample_id]["selectedVerdict"]["modelId"],
                }
            )
            rows[split].append({"messages": messages})
        samples_out.append({"split": split, "sample": sample})

    output_dir.mkdir(parents=True)
    _write_jsonl(output_dir / "train.jsonl", rows["train"])
    _write_jsonl(output_dir / "validation.jsonl", rows["validation"])
    _write_jsonl(output_dir / "records.jsonl", records)
    _write_jsonl(output_dir / "samples.jsonl", samples_out)

    source_manifest = json.loads((dataset_dir / "manifest.json").read_text(encoding="utf-8"))

    def distribution(field: str) -> dict[str, dict[str, int]]:
        return {
            split: dict(sorted(Counter(item["sample"][field] for item in samples_out if item["split"] == split).items()))
            for split in ("train", "validation")
        }

    files = {
        name: {"sha256": _sha256(output_dir / name), "bytes": (output_dir / name).stat().st_size}
        for name in ("train.jsonl", "validation.jsonl", "records.jsonl", "samples.jsonl")
    }
    manifest = {
        "datasetVersion": version,
        "releaseToolVersion": RELEASE_VERSION,
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "schemaVersion": SCHEMA_VERSION,
        "promptVersion": PROMPT_VERSION,
        "format": "chat messages; system/user from uml_schema.prompts, assistant = canonical IR JSON",
        "tasks": ["usecase", "class"],
        "lineage": source_manifest.get("lineage", "unspecified"),
        "sourceDatasetVersion": source_manifest.get("reviewedDatasetVersion"),
        "sourceManifestSha256": inputs.source_manifest_hash,
        "adjudicationSha256": inputs.adjudication_hash,
        "dedupManifestSha256": inputs.dedup_manifest_hash,
        "review": {
            "kind": review_kind,
            "packetSha256": review.packet_sha256,
            "sampleDecisionsSha256": review.sample_file_sha256,
            "pairDecisionsSha256": review.pair_file_sha256,
            "reviewed": len(required),
            "decisions": dict(sorted(Counter(row["decision"] for row in review.samples.values()).items())),
            "reviewers": sorted({row["reviewer"] for row in [*review.samples.values(), *review.pairs.values()]}),
        },
        "split": {"seed": seed, "validationFraction": validation_fraction, "groupedBy": "human keep_both similarity pairs"},
        "counts": {
            "candidates": len(inputs.candidates),
            "includedSamples": len(included),
            "excludedSamples": len(excluded),
            "trainSamples": sum(1 for value in splits.values() if value == "train"),
            "validationSamples": sum(1 for value in splits.values() if value == "validation"),
            "trainRecords": len(rows["train"]),
            "validationRecords": len(rows["validation"]),
        },
        "distribution": {field: distribution(field) for field in ("domain", "size", "style")},
        "excluded": excluded,
        "files": files,
    }
    _atomic_json(output_dir / "manifest.json", manifest)
    (output_dir / "README.md").write_text(
        f"# Dataset {version}\n\n"
        f"- Lineage: {manifest['lineage']}\n"
        f"- Samples: {len(included)} included, {len(excluded)} excluded of {len(inputs.candidates)} candidates\n"
        f"- Records: {len(rows['train'])} train, {len(rows['validation'])} validation (use case + class per sample)\n"
        f"- Schema {SCHEMA_VERSION}, prompt {PROMPT_VERSION}; prompts are byte-identical to `uml_schema.prompts`\n"
        f"- Review ({review_kind}): {len(required)} sample decisions by {', '.join(manifest['review']['reviewers'])}\n\n"
        "This directory is immutable. Build a new version instead of editing it.\n",
        encoding="utf-8",
        newline="\n",
    )
    return manifest


def verify_release(output_dir: Path) -> dict[str, Any]:
    manifest = json.loads((output_dir / "manifest.json").read_text(encoding="utf-8"))
    for name, metadata in manifest["files"].items():
        path = output_dir / name
        if not path.is_file() or _sha256(path) != metadata["sha256"] or path.stat().st_size != metadata["bytes"]:
            raise ValueError(f"release file hash drift: {name}")
    return manifest


__all__ = ["RELEASE_VERSION", "assign_splits", "build_release", "verify_release"]
