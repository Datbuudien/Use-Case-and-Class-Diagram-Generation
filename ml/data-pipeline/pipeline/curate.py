"""Apply reviewed corrections (``curation/*.json``) to an assembled candidate dataset.

``curate_test``: owner-reviewed corrections to the test split (marks the split's review kind). ``curate_sources``:
corrections to the splits a curation file names (e.g. the single-judge multiplicity sweep of train/validation).

Each edit names its target by class / actor names and states the value it expects to replace, so a stale or
mistargeted edit fails loudly. Every corrected sample must stay lint-clean. Run trees are never touched.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from uml_schema import lint

from .storage import _atomic_json


def _next_id(items: list[dict[str, Any]], prefix: str) -> str:
    numbers = [int(item["id"][len(prefix):]) for item in items if item["id"].startswith(prefix)]
    return f"{prefix}{max(numbers, default=0) + 1}"


def _apply(sample: dict[str, Any], edit: dict[str, Any]) -> None:
    if edit["op"] == "multiplicity":
        diagram = sample["class"]
        ids = {item["name"]: item["id"] for item in diagram["classes"]}
        matches = [
            relation for relation in diagram["relations"]
            if relation["from"] == ids.get(edit["from"]) and relation["to"] == ids.get(edit["to"])
            and relation.get(f"{edit['end']}Multiplicity") is not None
        ]
        if len(matches) != 1:
            raise ValueError(f"{sample['id']}: expected one {edit['from']} -> {edit['to']} relation, found {len(matches)}")
        key = f"{edit['end']}Multiplicity"
        if matches[0][key] != edit["old"]:
            raise ValueError(f"{sample['id']}: {key} is {matches[0][key]!r}, edit expects {edit['old']!r}")
        matches[0][key] = edit["new"]
    elif edit["op"] == "add-usecase":
        diagram = sample["usecase"]
        actor = next((a for a in diagram["actors"] if a["name"] == edit["actor"]), None)
        if actor is None:
            raise ValueError(f"{sample['id']}: actor {edit['actor']!r} not found")
        if any(u["name"] == edit["name"] for u in diagram["useCases"]):
            raise ValueError(f"{sample['id']}: use case {edit['name']!r} already exists")
        use_case = {"id": _next_id(diagram["useCases"], "uc"), "name": edit["name"], "description": edit["description"]}
        diagram["useCases"].append(use_case)
        diagram["relations"].append(
            {"id": _next_id(diagram["relations"], "r"), "type": "association", "from": actor["id"], "to": use_case["id"]}
        )
    else:
        raise ValueError(f"unknown curation op: {edit['op']}")


def _load(dataset_dir: Path, curation_path: Path, splits: tuple[str, ...]):
    curation = json.loads(curation_path.read_text(encoding="utf-8"))
    rows = [json.loads(line) for line in (dataset_dir / "sources.jsonl").read_text(encoding="utf-8").splitlines()]
    by_sample = {row["sample"]["id"]: row for row in rows}
    applied: dict[str, list[str]] = {}
    for edit in curation["edits"]:
        row = by_sample.get(edit["sampleId"])
        if row is None or row["split"] not in splits:
            raise ValueError(f"curation targets a sample outside the {'/'.join(splits)} split: {edit['sampleId']}")
        _apply(row["sample"], edit)
        applied.setdefault(edit["sampleId"], []).append(edit["why"])
    for sample_id, reasons in applied.items():
        row = by_sample[sample_id]
        errors = lint(row["sample"])
        if errors:
            raise ValueError(f"{sample_id} is not lint-clean after curation: {errors}")
        row["curation"] = [*row.get("curation", []), *reasons]
    return curation, rows, applied


def _save(dataset_dir: Path, rows: list[dict[str, Any]]) -> dict[str, Any]:
    data = ("\n".join(json.dumps(row, ensure_ascii=False, sort_keys=True) for row in rows) + "\n").encode("utf-8")
    (dataset_dir / "sources.jsonl").write_bytes(data)
    manifest = json.loads((dataset_dir / "manifest.json").read_text(encoding="utf-8"))
    manifest["sourcesSha256"] = hashlib.sha256(data).hexdigest()
    return manifest


def curate_test(dataset_dir: Path, curation_path: Path) -> dict[str, Any]:
    curation, rows, applied = _load(dataset_dir, curation_path, ("test",))
    for row in rows:
        if row["split"] == "test":
            row["review"] = curation["review"]["kind"]
    manifest = _save(dataset_dir, rows)
    manifest["testReview"] = {
        **curation["review"],
        "curationFile": curation_path.name,
        "curationSha256": hashlib.sha256(curation_path.read_bytes()).hexdigest(),
        "correctedSamples": sorted(applied),
    }
    _atomic_json(dataset_dir / "manifest.json", manifest)
    return manifest["testReview"]


def curate_sources(dataset_dir: Path, curation_path: Path) -> dict[str, Any]:
    curation = json.loads(curation_path.read_text(encoding="utf-8"))
    splits = tuple(curation["splits"])
    if "test" in splits:
        raise ValueError("test corrections go through curate_test (owner review)")
    curation, rows, applied = _load(dataset_dir, curation_path, splits)
    manifest = _save(dataset_dir, rows)
    entry = {
        **curation["review"],
        "splits": list(splits),
        "curationFile": curation_path.name,
        "curationSha256": hashlib.sha256(curation_path.read_bytes()).hexdigest(),
        "edits": len(curation["edits"]),
        "correctedSamples": sorted(applied),
    }
    manifest["curations"] = [*manifest.get("curations", []), entry]
    _atomic_json(dataset_dir / "manifest.json", manifest)
    return entry


__all__ = ["curate_sources", "curate_test"]
