"""Plan and build the derived edit/repair candidates of an assembled dataset (PLAN 8.5).

Deterministic and additive: reads ``sources.jsonl`` (plus the 8 frozen test_seed golden samples as test sources) and
writes ``derived/edits.jsonl``, ``derived/repairs.jsonl`` and ``derived/manifest.json``. Instructions for edits and
the semantic-repair confirmation are added by later steps; a derived record always keeps its source's split.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .derive import OPS, make_edit, make_semantic_repair, make_structural_repair, structured_diff
from .storage import _atomic_json

FAMILIES = {"usecase": ("node", "relation", "constraint"), "class": ("node", "member", "relation", "constraint")}
CELLS = [(kind, op) for kind in ("usecase", "class") for op in OPS]


def _rank(seed: str, *parts: object) -> str:
    return hashlib.sha256(":".join([seed, *map(str, parts)]).encode("utf-8")).hexdigest()


def _sources(dataset_dir: Path, samples_dir: Path) -> list[dict[str, Any]]:
    rows = [json.loads(line) for line in (dataset_dir / "sources.jsonl").read_text(encoding="utf-8").splitlines()]
    split = json.loads((samples_dir / "split_manifest.json").read_text(encoding="utf-8"))
    for sample_id in split["test_seed"]:
        sample = json.loads((samples_dir / f"{sample_id}.json").read_text(encoding="utf-8"))
        rows.append({"sourceId": f"golden_{sample_id}", "split": "test", "testSlice": "test-seed-golden", "sample": sample})
    return rows


def _pick(rows: list[dict[str, Any]], count: int, seed: str, tag: str) -> list[dict[str, Any]]:
    return sorted(rows, key=lambda r: _rank(seed, tag, r["sourceId"]))[:count]


def build_derived(
    dataset_dir: Path,
    samples_dir: Path,
    *,
    seed: str,
    edits_test: int,
    edits_trainval: int,
    repairs_test: int,
    repairs_trainval: int,
) -> dict[str, Any]:
    rows = _sources(dataset_dir, samples_dir)
    test = [r for r in rows if r["split"] == "test"]
    trainval = [r for r in rows if r["split"] != "test"]
    edits: list[dict[str, Any]] = []
    repairs: list[dict[str, Any]] = []
    skipped: Counter[str] = Counter()

    for group, edit_count, repair_count in (("test", edits_test, repairs_test), ("trainval", edits_trainval, repairs_trainval)):
        pool = test if group == "test" else trainval
        for index, row in enumerate(_pick(pool, edit_count, seed, f"edit-{group}")):
            sample = row["sample"]
            built = None
            cell_order = CELLS[index % len(CELLS):] + CELLS[: index % len(CELLS)]
            for kind, op in cell_order:  # the planned cell first, the next cells as fallback
                families = FAMILIES[kind]
                start = (index // len(CELLS)) % len(families)
                for family in families[start:] + families[:start]:
                    built = make_edit(sample[kind], kind, op, family, f"{seed}:{row['sourceId']}")
                    if built is not None:
                        break
                if built is not None:
                    break
                skipped[f"edit:{kind}:{op}"] += 1
            if built is None:
                skipped["edit:none"] += 1
                continue
            edits.append({
                "recordId": "edit_" + hashlib.sha256(f"{seed}:{row['sourceId']}".encode()).hexdigest()[:16],
                "sourceId": row["sourceId"],
                "split": row["split"],
                "language": sample["language"],
                "diagram": built.kind,
                "op": built.op,
                "family": built.family,
                "requirements": sample["requirements"],
                "current": built.before,
                "target": built.after,
                "diff": structured_diff(built.before, built.after, built.kind),
                "changes": [asdict(change) for change in built.changes],
                "instruction": None,
            })
        for index, row in enumerate(_pick(pool, repair_count, seed, f"repair-{group}")):
            sample = row["sample"]
            kind = ("usecase", "class")[index % 2] if index % 4 < 2 else ("class", "usecase")[index % 2]
            mode = "structural" if index % 2 == 0 else "semantic"
            case = None
            for k in (kind, "class" if kind == "usecase" else "usecase"):
                case = (
                    make_structural_repair(sample[k], k, f"{seed}:{row['sourceId']}", 1 + index % 3)
                    or make_structural_repair(sample[k], k, f"{seed}:{row['sourceId']}", 1)
                    if mode == "structural"
                    else make_semantic_repair(sample, k, f"{seed}:{row['sourceId']}")
                )
                if case is not None:
                    break
            if case is None:
                skipped[f"repair:{mode}"] += 1
                continue
            repairs.append({
                "recordId": "repair_" + hashlib.sha256(f"{seed}:{row['sourceId']}".encode()).hexdigest()[:16],
                "sourceId": row["sourceId"],
                "split": row["split"],
                "language": sample["language"],
                "diagram": case.kind,
                "mode": case.mode,
                "faults": case.faults,
                "requirements": sample["requirements"],
                "current": case.broken,
                "errors": case.errors,
                "target": case.target,
                "confirmed": None if case.mode == "semantic" else True,
            })

    out = dataset_dir / "derived"
    out.mkdir(exist_ok=True)
    for name, items in (("edits.jsonl", edits), ("repairs.jsonl", repairs)):
        (out / name).write_text(
            "".join(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n" for item in items), encoding="utf-8", newline="\n"
        )
    manifest = {
        "version": 1,
        "seed": seed,
        "edits": {
            "total": len(edits),
            "bySplit": dict(Counter(e["split"] for e in edits)),
            "byCell": dict(sorted(Counter(f"{e['diagram']}:{e['op']}" for e in edits).items())),
            "byFamily": dict(sorted(Counter(f"{e['diagram']}:{e['family']}" for e in edits).items())),
        },
        "repairs": {
            "total": len(repairs),
            "bySplit": dict(Counter(r["split"] for r in repairs)),
            "byMode": dict(Counter(f"{r['diagram']}:{r['mode']}" for r in repairs)),
            "byFault": dict(sorted(Counter(f for r in repairs for f in r["faults"]).items())),
        },
        "skipped": dict(skipped),
    }
    _atomic_json(out / "manifest.json", manifest)
    return manifest


__all__ = ["build_derived"]
