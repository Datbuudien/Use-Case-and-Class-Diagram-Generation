"""Verify a targeted release (W8 part 3) against the release it extends.

Checks, all from files on disk:
- the release's own file hashes (``verify_release``) and its binding to the candidate's ``sources.jsonl``;
- the test split is byte-identical to the base release (same ``test.jsonl`` hash and test counts);
- additive: every base record is still there unchanged (split, task, prompt hash, target hash), and every other
  record is a targeted one;
- targeted records are train/validation only, never share a prompt or a target with a test record, and their
  source requirements stay below the test-leak threshold against every test source and the golden test_seed;
- every targeted assistant target is lint-clean, and every targeted repair's ``errors`` equal lint of its input.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

from uml_schema import lint_class, lint_usecase

from .assemble import TEST_LEAK_MIN
from .dedup import exact_jaccard, shingles
from .release import verify_release

LINT = {"usecase": lint_usecase, "class": lint_class}


def _rows(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _key(record: dict[str, Any]) -> tuple[str, str, str, str]:
    return (record["split"], record["task"], record["promptSha256"], record["targetSha256"])


def verify_targeted(release: Path, base_release: Path, candidate: Path, samples_dir: Path) -> dict[str, Any]:
    problems: list[str] = []
    manifest = verify_release(release)
    base_manifest = verify_release(base_release)
    sources_sha = hashlib.sha256((candidate / "sources.jsonl").read_bytes()).hexdigest()
    if manifest["sources"]["candidateSourcesSha256"] != sources_sha:
        problems.append("release is not bound to the candidate's sources.jsonl")
    if manifest["files"]["test.jsonl"] != base_manifest["files"]["test.jsonl"]:
        problems.append("test.jsonl differs from the base release")
    if manifest["counts"]["test"] != base_manifest["counts"]["test"]:
        problems.append("test counts differ from the base release")

    records = _rows(release / "records.jsonl")
    base_records = _rows(base_release / "records.jsonl")
    current = Counter(_key(r) for r in records if "targeted" not in r)
    if current != Counter(_key(r) for r in base_records):
        problems.append("non-targeted records differ from the base release")
    targeted = [r for r in records if "targeted" in r]
    test_hashes = {h for r in records if r["split"] == "test" for h in (r["promptSha256"], r["targetSha256"])}

    sources = {row["sourceId"]: row for row in _rows(candidate / "sources.jsonl")}
    split = json.loads((samples_dir / "split_manifest.json").read_text(encoding="utf-8"))
    tests = [shingles(row["sample"]["requirements"]) for row in sources.values() if row["split"] == "test"]
    tests += [shingles(json.loads((samples_dir / f"{name}.json").read_text(encoding="utf-8"))["requirements"])
              for name in split["test_seed"]]
    leaks: dict[str, float] = {}
    lines = {name: (release / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()
             for name in ("train", "validation")}
    for record in targeted:
        if record["split"] not in ("train", "validation"):
            problems.append(f"targeted record in {record['split']}: {record.get('recordId', record['sourceId'])}")
            continue
        if {record["promptSha256"], record["targetSha256"]} & test_hashes:
            problems.append(f"targeted record shares a prompt/target with test: {record.get('recordId', record['sourceId'])}")
        source_id = record["sourceId"]
        if source_id not in leaks:
            mine = shingles(sources[source_id]["sample"]["requirements"])
            leaks[source_id] = max((exact_jaccard(mine, t) for t in tests), default=0.0)
        kind = record["task"] if record["task"] in LINT else record["diagram"]
        message = json.loads(lines[record["split"]][record["line"] - 1])["messages"][-1]["content"]
        if LINT[kind](json.loads(message)):
            problems.append(f"targeted target is not lint-clean: {record.get('recordId', source_id)}")
    leaking = sorted(s for s, v in leaks.items() if v >= TEST_LEAK_MIN)
    if leaking:
        problems.append(f"targeted sources leak into test: {leaking}")
    duplicates = [k for k, n in Counter(_key(r) for r in targeted).items() if n > 1]
    if duplicates:
        problems.append(f"{len(duplicates)} duplicated targeted records")
    for repair in _rows(candidate / "derived" / "repairs.jsonl"):
        if "targeted" in repair and LINT[repair["diagram"]](repair["current"]) != repair["errors"]:
            problems.append(f"repair errors are not the lint of its input: {repair['recordId']}")

    by_slice = Counter(
        (r["split"], r["task"], r["targeted"]["slice"] if isinstance(r["targeted"], dict) else "focused-source")
        for r in targeted
    )
    return {
        "ok": not problems,
        "problems": problems,
        "datasetVersion": manifest["datasetVersion"],
        "baseVersion": base_manifest["datasetVersion"],
        "testSha256": manifest["files"]["test.jsonl"]["sha256"],
        "records": {"total": len(records), "base": len(base_records), "targeted": len(targeted)},
        "targetedBySplitTaskSlice": {"/".join(k): v for k, v in sorted(by_slice.items())},
        "maxTestJaccard": round(max(leaks.values(), default=0.0), 3),
        "testLeakThreshold": TEST_LEAK_MIN,
    }


__all__ = ["verify_targeted"]
