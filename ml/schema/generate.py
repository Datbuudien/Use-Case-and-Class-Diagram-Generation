#!/usr/bin/env python3
"""Lint source samples and generate canonical JSON/JSONL artifacts.

Usage::

    python generate.py --check
    python generate.py --write --output-dir DIR
    python generate.py --write --force-frozen

The whole source batch is validated before any output is touched. Write mode
stages every artifact before replacing canonical files. Check mode never writes
and reports missing, stale, and stray ``sample_*.json`` files. Check mode is the
safe default. A directory containing ``freeze_manifest.json`` is write-protected
unless ``--force-frozen`` is supplied explicitly.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

from uml_schema import lint
from samples_src import samples


HERE = Path(__file__).resolve().parent / "samples"


def dumps(value: Any) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def jsonl(values: list[dict[str, Any]]) -> str:
    return "".join(json.dumps(value, ensure_ascii=False) + "\n" for value in values)


def sample_label(sample: Any, index: int) -> str:
    if isinstance(sample, dict) and isinstance(sample.get("id"), str):
        return sample["id"]
    return f"<sample #{index + 1}>"


def validate_batch(values: list[Any]) -> int:
    error_count = 0
    for index, sample in enumerate(values):
        try:
            errors = lint(sample)
        except Exception as error:  # generator must still fail cleanly
            errors = [{"code": "internal", "path": "", "message": repr(error)}]

        label = sample_label(sample, index)
        if errors:
            print(f"{label} INVALID")
        else:
            print(
                sample["id"],
                sample["size"],
                f"UC={len(sample['usecase']['useCases'])}",
                f"classes={len(sample['class']['classes'])}",
                "constraints="
                f"{len(sample['usecase']['constraints'])}+"
                f"{len(sample['class']['constraints'])}",
                "OK",
            )
        for error in errors:
            print(
                f"   ERROR [{error['code']}] {error['path']}: "
                f"{error['message']}"
            )
        error_count += len(errors)

    ids = [
        sample.get("id")
        for sample in values
        if isinstance(sample, dict) and isinstance(sample.get("id"), str)
    ]
    duplicates = sorted(value for value, count in Counter(ids).items() if count > 1)
    for duplicate in duplicates:
        print(f"ERROR duplicate sample id: {duplicate}")
        error_count += 1
    return error_count


def expected_artifacts(values: list[dict[str, Any]]) -> dict[str, bytes]:
    ordered = sorted(values, key=lambda sample: sample["id"])
    artifacts = {
        f"{sample['id']}.json": dumps(sample).encode("utf-8") for sample in ordered
    }
    artifacts["samples.jsonl"] = jsonl(ordered).encode("utf-8")
    return artifacts


def stray_sample_files(output_dir: Path, expected: set[str]) -> list[Path]:
    if not output_dir.is_dir():
        return []
    return sorted(
        path
        for path in output_dir.glob("sample_*.json")
        if path.name not in expected
    )


def check_artifacts(output_dir: Path, artifacts: dict[str, bytes]) -> int:
    problems = 0
    for name, expected in artifacts.items():
        path = output_dir / name
        try:
            actual = path.read_bytes()
        except FileNotFoundError:
            actual = None
        except OSError as error:
            print(f"IO ERROR {path}: {error}")
            problems += 1
            continue
        if actual != expected:
            print("DRIFT", path)
            problems += 1

    expected_samples = {name for name in artifacts if name.startswith("sample_")}
    for path in stray_sample_files(output_dir, expected_samples):
        print("STRAY", path)
        problems += 1
    print("check: OK" if not problems else f"check: {problems} problem(s)")
    return 1 if problems else 0


def write_artifacts(
    output_dir: Path,
    artifacts: dict[str, bytes],
    force_frozen: bool = False,
) -> int:
    freeze_lock = output_dir / "freeze_manifest.json"
    if freeze_lock.exists() and not force_frozen:
        print(
            f"Refusing to write frozen output {output_dir}; "
            "pass --force-frozen only after intentionally bumping the dataset version."
        )
        return 1

    try:
        output_dir.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        print(f"IO ERROR creating {output_dir}: {error}")
        return 1

    expected_samples = {name for name in artifacts if name.startswith("sample_")}
    strays = stray_sample_files(output_dir, expected_samples)
    if strays:
        for path in strays:
            print("STRAY", path)
        print("Refusing to write while stray sample JSON files exist.")
        return 1

    try:
        with tempfile.TemporaryDirectory(prefix=".sample-generate-", dir=output_dir) as temp:
            stage = Path(temp)
            for name, content in artifacts.items():
                (stage / name).write_bytes(content)
            for name in artifacts:
                os.replace(stage / name, output_dir / name)
    except OSError as error:
        print(f"IO ERROR writing canonical artifacts: {error}")
        return 1

    print(f"\nwrote {len(artifacts) - 1} samples to {output_dir}")
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=HERE)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--check", action="store_true", help="Verify artifacts (default).")
    actions.add_argument("--write", action="store_true", help="Regenerate canonical artifacts.")
    parser.add_argument(
        "--force-frozen",
        action="store_true",
        help="Allow --write into an output directory containing freeze_manifest.json.",
    )
    args = parser.parse_args(argv)
    if args.force_frozen and not args.write:
        parser.error("--force-frozen is valid only with --write")
    if not args.write:
        args.check = True
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    error_count = validate_batch(samples)
    if error_count:
        print(f"\n{error_count} error(s) — nothing written.")
        return 1

    artifacts = expected_artifacts(samples)
    output_dir = args.output_dir.resolve()
    if args.check:
        return check_artifacts(output_dir, artifacts)
    return write_artifacts(output_dir, artifacts, force_frozen=args.force_frozen)


if __name__ == "__main__":
    sys.exit(main())
