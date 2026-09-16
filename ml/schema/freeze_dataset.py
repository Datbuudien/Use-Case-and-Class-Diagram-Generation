#!/usr/bin/env python3
"""Create or verify the semantic checksum lock for a frozen dataset release."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from datetime import date
from pathlib import Path
from typing import Any


HERE = Path(__file__).resolve().parent / "samples"
LOCK_PATH = HERE / "freeze_manifest.json"


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def load_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def load_jsonl(path: Path) -> list[Any]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def validate_split(split: dict[str, Any], sample_ids: list[str]) -> None:
    split_names = ("few_shot", "test_seed", "train")
    split_lists: list[list[str]] = []
    for name in split_names:
        values = split.get(name)
        if not isinstance(values, list) or not all(
            isinstance(value, str) for value in values
        ):
            raise ValueError(f"split manifest {name!r} must be a list of sample ids")
        split_lists.append(values)

    assigned = [sample_id for values in split_lists for sample_id in values]
    if len(assigned) != len(set(assigned)):
        raise ValueError("split manifest assignments must be pairwise disjoint")
    if sorted(assigned) != sorted(sample_ids):
        raise ValueError(
            "split manifest must contain every canonical sample id exactly once"
        )


def build_manifest(frozen_on: str) -> dict[str, Any]:
    date.fromisoformat(frozen_on)
    sample_paths = sorted(HERE.glob("sample_*.json"))
    if not sample_paths:
        raise ValueError("no canonical sample_*.json files found")

    sample_objects = [load_json(path) for path in sample_paths]
    expected_names = [f"{sample['id']}.json" for sample in sample_objects]
    actual_names = [path.name for path in sample_paths]
    if actual_names != expected_names:
        raise ValueError(
            f"sample filename/id mismatch: expected {expected_names}, found {actual_names}"
        )

    schema_versions = {sample["schemaVersion"] for sample in sample_objects}
    if len(schema_versions) != 1:
        raise ValueError(f"mixed sample schema versions: {sorted(schema_versions)}")
    schema_version = schema_versions.pop()

    split = load_json(HERE / "split_manifest.json")
    if split["schemaVersion"] != schema_version:
        raise ValueError("split manifest schemaVersion does not match the samples")
    dataset_version = split["datasetVersion"]
    if not isinstance(dataset_version, str) or not dataset_version.strip():
        raise ValueError("split manifest datasetVersion must be a non-empty string")
    validate_split(split, [sample["id"] for sample in sample_objects])

    jsonl_rows = load_jsonl(HERE / "samples.jsonl")
    if jsonl_rows != sample_objects:
        raise ValueError("samples.jsonl does not match canonical sample JSON files")

    sample_entries = [
        {
            "id": sample["id"],
            "path": path.name,
            "sha256": sha256(canonical_bytes(sample)),
        }
        for path, sample in zip(sample_paths, sample_objects)
    ]
    split_hash = sha256(canonical_bytes(split))
    jsonl_hash = sha256(b"\n".join(canonical_bytes(row) for row in jsonl_rows) + b"\n")
    fingerprint_payload = {
        "schemaVersion": schema_version,
        "datasetVersion": dataset_version,
        "samples": sample_objects,
        "split": split,
    }

    return {
        "formatVersion": 1,
        "status": "frozen",
        "schemaVersion": schema_version,
        "datasetVersion": dataset_version,
        "frozenOn": frozen_on,
        "sampleCount": len(sample_objects),
        "samples": sample_entries,
        "samplesJsonl": {
            "path": "samples.jsonl",
            "sha256": jsonl_hash,
        },
        "splitManifest": {
            "path": "split_manifest.json",
            "sha256": split_hash,
        },
        "datasetFingerprint": sha256(canonical_bytes(fingerprint_payload)),
    }


def serialized_manifest(manifest: dict[str, Any]) -> bytes:
    return (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def write_manifest(manifest: dict[str, Any], force: bool) -> int:
    if LOCK_PATH.exists():
        if not force:
            print(
                f"Refusing to overwrite existing {LOCK_PATH.name}; "
                "pass --force intentionally."
            )
            return 1
        try:
            locked = load_json(LOCK_PATH)
        except (OSError, json.JSONDecodeError) as error:
            print(f"Cannot verify existing {LOCK_PATH.name}: {error}")
            return 1
        changed = locked.get("datasetFingerprint") != manifest["datasetFingerprint"]
        same_version = locked.get("datasetVersion") == manifest["datasetVersion"]
        if changed and same_version:
            print(
                "Refusing to freeze changed data under the existing datasetVersion; "
                "bump datasetVersion first."
            )
            return 1
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            prefix=".freeze-manifest-",
            suffix=".json",
            dir=LOCK_PATH.parent,
            delete=False,
        ) as handle:
            temporary = Path(handle.name)
            handle.write(serialized_manifest(manifest))
        os.replace(temporary, LOCK_PATH)
    except OSError as error:
        print(f"IO ERROR writing {LOCK_PATH}: {error}")
        return 1
    finally:
        if temporary is not None and temporary.exists():
            try:
                temporary.unlink()
            except OSError:
                pass
    print(f"Wrote {LOCK_PATH.name}")
    print(f"datasetFingerprint: {manifest['datasetFingerprint']}")
    return 0


def check_manifest() -> int:
    try:
        locked = load_json(LOCK_PATH)
        if locked.get("status") != "frozen":
            raise ValueError("freeze manifest status must be 'frozen'")
        expected = build_manifest(locked["frozenOn"])
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        print(f"FREEZE CHECK ERROR: {error}")
        return 1

    if locked != expected:
        print("FREEZE DRIFT: canonical dataset differs from freeze_manifest.json")
        print(f"locked fingerprint:  {locked.get('datasetFingerprint', '<missing>')}")
        print(f"current fingerprint: {expected['datasetFingerprint']}")
        return 1
    print(
        f"freeze: OK — {locked['datasetVersion']}, {locked['sampleCount']} samples, "
        f"fingerprint {locked['datasetFingerprint']}"
    )
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--write", action="store_true", help="Create the freeze manifest.")
    actions.add_argument("--check", action="store_true", help="Verify the existing freeze manifest.")
    parser.add_argument("--frozen-on", help="Freeze date in YYYY-MM-DD form; required with --write.")
    parser.add_argument("--force", action="store_true", help="Allow intentional replacement with --write.")
    args = parser.parse_args(argv)
    if args.write and not args.frozen_on:
        parser.error("--frozen-on is required with --write")
    if args.force and not args.write:
        parser.error("--force is valid only with --write")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.write:
        try:
            manifest = build_manifest(args.frozen_on)
        except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
            print(f"FREEZE ERROR: {error}")
            return 1
        return write_manifest(manifest, args.force)
    return check_manifest()


if __name__ == "__main__":
    sys.exit(main())
