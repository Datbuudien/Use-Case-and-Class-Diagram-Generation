"""Targeted data v3 (W8 part 3): extend a released candidate with sources and derived records aimed at product failures.

Additive over the base candidate (``uml-v1.1-candidate``): its ``sources.jsonl``, ``derived/*.jsonl`` and
``curation-work`` are copied byte for byte and only appended to, so every base record, and the whole test split, is
rebuilt unchanged by ``release-v1``. Every step re-checks the decision gate through the focus (``focus.load_focus``).

1. ``assemble_targeted``: ACCEPTED sources of the focused runs join train/validation after the same admission rules as
   ``assemble`` (near-golden > 0.8, duplicate >= threshold against every base and earlier source, test leak >= 0.5
   against every test source including the golden test_seed); a seeded, stratified 10% goes to validation.
2. the multiplicity sweep runs on the new sources only (the base sweep results are carried, so they are not pending).
3. ``derive_targeted``: the decision's edit/repair slices from all train/validation sources (``derive_targeted.py``),
   exact duplicates of any existing derived record skipped; records keep their source's split.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .assemble import (
    GOLDEN_SIMILARITY_MAX,
    TEST_LEAK_MIN,
    Source,
    _stratified_pick,
    collect,
)
from .dedup import exact_jaccard, shingles
from .derive import _rank, structured_diff
from .derive_targeted import (
    enum_relation_repair,
    node_edit,
    orphan_repair,
    product_likeness,
    relation_edit,
    richness,
    unknown_type_repair,
)
from .focus import Focus
from .storage import _atomic_json

DEFAULT_QUOTAS = {
    "add-actor": 40,
    "add-usecase": 25,
    "add-relation": 20,
    "delete-node": 30,
    "orphan-usecase": 40,
    "enum-relation": 30,
    "unknown-type": 30,
}
FAMILY = {  # slice -> failure family of the decision record it answers
    "add-actor": "edit:unrequested-delete",
    "add-usecase": "edit:unrequested-delete",
    "add-relation": "edit:unrequested-delete",
    "delete-node": "edit:missing-endpoint",
    "orphan-usecase": "usecase:orphan-usecase",
    "enum-relation": "class:enum-relation",
    "unknown-type": "class:unknown-type",
}
EDIT_SLICES = ("add-actor", "add-usecase", "add-relation", "delete-node")
MAX_USES_PER_SOURCE = 2


def _rows(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _line(row: dict[str, Any]) -> str:
    return json.dumps(row, ensure_ascii=False, sort_keys=True)


def _counts(rows: list[dict[str, Any]]) -> dict[str, Any]:
    tally: dict[str, dict[str, int]] = {"domain": {}, "size": {}, "language": {}, "style": {}}
    for row in rows:
        for key in tally:
            value = str(row["sample"][key])
            tally[key][value] = tally[key].get(value, 0) + 1
    return {"total": len(rows), **{k: dict(sorted(v.items())) for k, v in tally.items()}}


def assemble_targeted(
    *,
    base_dir: Path,
    run_dirs: list[Path],
    samples_dir: Path,
    out_dir: Path,
    focus: Focus,
    seed: str,
    validation_fraction: float = 0.1,
    duplicate_threshold: float = 0.9,
) -> dict[str, Any]:
    if out_dir.exists():
        raise FileExistsError(f"candidate directory already exists: {out_dir}")
    if not 0 <= validation_fraction < 0.5:
        raise ValueError("validation fraction must be in [0, 0.5)")
    base_bytes = (base_dir / "sources.jsonl").read_bytes()
    base_manifest = json.loads((base_dir / "manifest.json").read_text(encoding="utf-8"))
    if hashlib.sha256(base_bytes).hexdigest() != base_manifest["sourcesSha256"]:
        raise ValueError("base sources.jsonl does not match its manifest")
    base_rows = [json.loads(line) for line in base_bytes.decode("utf-8").splitlines()]
    split = json.loads((samples_dir / "split_manifest.json").read_text(encoding="utf-8"))
    golden = {name: shingles(json.loads((samples_dir / f"{name}.json").read_text(encoding="utf-8"))["requirements"])
              for name in split["few_shot"] + split["test_seed"]}
    tests = [(r["sourceId"], shingles(r["sample"]["requirements"])) for r in base_rows if r["split"] == "test"]
    tests += [(f"golden_{name}", golden[name]) for name in split["test_seed"]]
    seen = [(r["sourceId"], shingles(r["sample"]["requirements"])) for r in base_rows if r["split"] != "test"]
    base_ids = {r["sourceId"] for r in base_rows}
    base_samples = {r["sample"]["id"] for r in base_rows}

    dropped: list[dict[str, Any]] = []
    admitted: list[Source] = []
    for source in sorted(collect(run_dirs), key=lambda s: s.source_id):
        if source.seed.get("focus") != focus.spec.id:
            raise ValueError(f"{source.source_id} was not planned with focus {focus.spec.id}")
        if source.source_id in base_ids or source.sample["id"] in base_samples:
            raise ValueError(f"{source.source_id} / {source.sample['id']} is already in the base candidate")
        near = max((exact_jaccard(source.shingle_set, g), n) for n, g in golden.items())
        leak = max(((exact_jaccard(source.shingle_set, s), n) for n, s in tests), default=(0.0, ""))
        twin = max(((exact_jaccard(source.shingle_set, s), n) for n, s in seen), default=(0.0, ""))
        if near[0] > GOLDEN_SIMILARITY_MAX:
            dropped.append({"sourceId": source.source_id, "reason": "near-golden", "with": near[1], "jaccard": round(near[0], 3)})
        elif leak[0] >= TEST_LEAK_MIN:
            dropped.append({"sourceId": source.source_id, "reason": "test-leak", "with": leak[1], "jaccard": round(leak[0], 3)})
        elif twin[0] >= duplicate_threshold:
            dropped.append({"sourceId": source.source_id, "reason": "duplicate", "with": twin[1], "jaccard": round(twin[0], 3)})
        else:
            admitted.append(source)
            seen.append((source.source_id, source.shingle_set))
    validation = {s.source_id for s in _stratified_pick(admitted, round(len(admitted) * validation_fraction),
                                                         seed + ":validation")}
    new_rows = [
        {"sourceId": s.source_id, "split": "validation" if s.source_id in validation else "train", "testSlice": None,
         "run": s.run, "seed": s.seed, "sample": s.sample, "targeted": focus.spec.id}
        for s in admitted
    ]

    out_dir.mkdir(parents=True)
    data = base_bytes + "".join(_line(row) + "\n" for row in new_rows).encode("utf-8")
    (out_dir / "sources.jsonl").write_bytes(data)
    shutil.copytree(base_dir / "derived", out_dir / "derived")
    if (base_dir / "curation-work").is_dir():
        shutil.copytree(base_dir / "curation-work", out_dir / "curation-work")
    rows = base_rows + new_rows
    manifest = dict(base_manifest)
    manifest["sourcesSha256"] = hashlib.sha256(data).hexdigest()
    manifest["splits"] = {**base_manifest["splits"],
                          "train": _counts([r for r in rows if r["split"] == "train"]),
                          "validation": _counts([r for r in rows if r["split"] == "validation"])}
    manifest["targeted"] = {
        "focus": focus.spec.id,
        "decisionSha256": focus.decisionSha256,
        "gateOutcome": focus.gateOutcome,
        "baseCandidate": base_dir.name,
        "baseSourcesSha256": base_manifest["sourcesSha256"],
        "runs": [d.name for d in run_dirs],
        "seed": seed,
        "added": dict(Counter(r["split"] for r in new_rows)),
        "addedSamples": sorted(r["sample"]["id"] for r in new_rows),
        "dropped": dropped,
        "thresholds": {"goldenJaccardMax": GOLDEN_SIMILARITY_MAX, "duplicateJaccard": duplicate_threshold,
                       "testLeakJaccard": TEST_LEAK_MIN, "testLeakAgainst": "every test source + golden test_seed"},
    }
    _atomic_json(out_dir / "manifest.json", manifest)
    return manifest["targeted"]


def _pair_key(diagram: str, current: dict[str, Any], target: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps([diagram, current, target], sort_keys=True).encode("utf-8")).hexdigest()


def _build(slice_name: str, sample: dict[str, Any], seed: str):
    """(record kind, diagram, payload, variants) or None."""

    if slice_name == "add-actor":
        pair = node_edit(sample["usecase"], "create", "actor", seed)
        return None if pair is None else ("edit", pair, [pair.changes[0].element])
    if slice_name == "add-usecase":
        pair = node_edit(sample["usecase"], "create", "useCase", seed)
        return None if pair is None else ("edit", pair, ["useCase"])
    if slice_name == "add-relation":
        pair = relation_edit(sample["usecase"], seed)
        return None if pair is None else ("edit", pair, ["relation"])
    if slice_name == "delete-node":
        element = ("actor", "useCase")[int(_rank(seed, "delete-element"), 16) % 2]
        pair = node_edit(sample["usecase"], "delete", element, seed) or node_edit(
            sample["usecase"], "delete", "useCase" if element == "actor" else "actor", seed)
        return None if pair is None else ("edit", pair, [pair.changes[0].element])
    if slice_name == "orphan-usecase":
        count = 1 + int(_rank(seed, "orphans"), 16) % 2
        built = orphan_repair(sample["usecase"], seed, count) or (orphan_repair(sample["usecase"], seed, 1) if count > 1 else None)
        return None if built is None else ("repair", *built)
    if slice_name == "enum-relation":
        built = enum_relation_repair(sample["class"], seed)
        return None if built is None else ("repair", *built)
    if slice_name == "unknown-type":
        built = unknown_type_repair(sample, seed, prefer_external=int(_rank(seed, "external"), 16) % 3 != 0)  # ~2/3
        return None if built is None else ("repair", *built)
    raise ValueError(f"unknown slice: {slice_name}")


def derive_targeted(
    dataset_dir: Path,
    *,
    focus: Focus,
    seed: str,
    quotas: dict[str, int] | None = None,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    manifest_path = dataset_dir / "derived" / "manifest.json"
    derived_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if "targeted" in derived_manifest:
        raise FileExistsError("targeted records were already derived for this candidate")
    source_manifest = json.loads((dataset_dir / "manifest.json").read_text(encoding="utf-8"))
    if source_manifest.get("targeted", {}).get("decisionSha256") != focus.decisionSha256:
        raise ValueError("the candidate was assembled against a different decision record")
    quotas = dict(DEFAULT_QUOTAS if quotas is None else quotas)
    rows = [json.loads(line) for line in (dataset_dir / "sources.jsonl").read_text(encoding="utf-8").splitlines()]
    pool = [r for r in rows if r["split"] in ("train", "validation")]
    edits_path, repairs_path = dataset_dir / "derived" / "edits.jsonl", dataset_dir / "derived" / "repairs.jsonl"
    existing = {_pair_key(r["diagram"], r["current"], r["target"]) for r in _rows(edits_path) + _rows(repairs_path)}
    uses: Counter[str] = Counter()
    new_edits: list[dict[str, Any]] = []
    new_repairs: list[dict[str, Any]] = []
    report: dict[str, Any] = {}
    duplicates = 0
    for slice_name, quota in quotas.items():
        def order(row: dict[str, Any], slice_name: str = slice_name) -> tuple[Any, ...]:
            rank = _rank(seed, slice_name, row["sourceId"])
            if slice_name in EDIT_SLICES:
                return (tuple(-x for x in richness(row["sample"])), rank)
            return (-product_likeness(slice_name, row["sample"]), rank)

        built_count, variants, by_split = 0, Counter(), Counter()
        for row in sorted(pool, key=order):
            if built_count == quota:
                break
            if uses[row["sourceId"]] >= MAX_USES_PER_SOURCE:
                continue
            record_seed = f"{seed}:{slice_name}:{row['sourceId']}"
            built = _build(slice_name, row["sample"], record_seed)
            if built is None:
                continue
            kind, payload, variant = built
            current, target = (payload.before, payload.after) if kind == "edit" else (payload.broken, payload.target)
            key = _pair_key(payload.kind, current, target)
            if key in existing:
                duplicates += 1
                continue
            existing.add(key)
            uses[row["sourceId"]] += 1
            built_count += 1
            variants.update(variant)
            by_split[row["split"]] += 1
            sample = row["sample"]
            meta = {"family": FAMILY[slice_name], "slice": slice_name, "variants": variant, "focusSource": "targeted" in row}
            base = {"sourceId": row["sourceId"], "split": row["split"], "language": sample["language"],
                    "diagram": payload.kind, "requirements": sample["requirements"], "current": current, "target": target,
                    "targeted": meta}
            digest_id = hashlib.sha256(record_seed.encode("utf-8")).hexdigest()[:16]
            if kind == "edit":
                new_edits.append({**base, "recordId": f"edit_{digest_id}", "op": payload.op, "family": payload.family,
                                  "diff": structured_diff(payload.before, payload.after, payload.kind),
                                  "changes": [asdict(c) for c in payload.changes], "instruction": None})
            else:
                new_repairs.append({**base, "recordId": f"repair_{digest_id}", "mode": payload.mode, "faults": payload.faults,
                                    "errors": payload.errors, "confirmed": True})
        report[slice_name] = {"family": FAMILY[slice_name], "quota": quota, "built": built_count,
                              "bySplit": dict(sorted(by_split.items())), "variants": dict(sorted(variants.items()))}
        log(f"{slice_name}: {built_count}/{quota}")
    for path, items in ((edits_path, new_edits), (repairs_path, new_repairs)):
        with path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.writelines(_line(item) + "\n" for item in items)
    derived_manifest["targeted"] = {
        "seed": seed,
        "focus": focus.spec.id,
        "decisionSha256": focus.decisionSha256,
        "edits": len(new_edits),
        "repairs": len(new_repairs),
        "slices": report,
        "skippedExactDuplicates": duplicates,
        "maxUsesPerSource": MAX_USES_PER_SOURCE,
    }
    _atomic_json(manifest_path, derived_manifest)
    return derived_manifest["targeted"]


__all__ = ["DEFAULT_QUOTAS", "FAMILY", "assemble_targeted", "derive_targeted"]
