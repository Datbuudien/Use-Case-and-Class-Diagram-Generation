"""Release a pipeline-v1 dataset version (PLAN 8.5/8.6): generation + edit + repair SFT records with frozen splits.

Same record format as ``release.py``: chat messages whose system/user come byte-identically from
``uml_schema.prompts`` and whose assistant turn is the canonical IR JSON (round-trip checked). Additive: the source
candidate directory is only read. Derived records are excluded when the light review flagged them, the edit
instruction fails the current code check, or a source curation made them stale.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from uml_schema import PROMPT_VERSION, SCHEMA_VERSION
from uml_schema.prompts import build_class_messages, build_edit_messages, build_repair_messages, build_usecase_messages

from .derive_plan import _sources
from .derive_review import instruction_problem
from .fewshot import _canonical
from .release import _hash, _write_jsonl
from .storage import _atomic_json, _sha256
from .validation import parse_diagram

SPLITS = ("train", "validation", "test")


def _read(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _target(diagram: dict[str, Any], kind: str, where: str) -> str:
    text = _canonical(diagram, kind)
    if parse_diagram(text, kind).value != diagram:
        raise ValueError(f"{where}: training target does not round-trip")
    return text


def build_release_v1(dataset_dir: Path, samples_dir: Path, output_dir: Path, *, version: str) -> dict[str, Any]:
    if output_dir.exists():
        raise FileExistsError(f"release directory already exists: {output_dir}")
    sources = _sources(dataset_dir, samples_dir)
    edits = _read(dataset_dir / "derived" / "edits.jsonl")
    repairs = _read(dataset_dir / "derived" / "repairs.jsonl")
    rows: dict[str, list[dict[str, Any]]] = {split: [] for split in SPLITS}
    records: list[dict[str, Any]] = []
    excluded: Counter[str] = Counter()

    def add(split: str, task: str, source: dict[str, Any], prompt: list[dict[str, str]], target: str, **meta: Any) -> None:
        records.append({"split": split, "task": task, "sourceId": source["sourceId"], "line": len(rows[split]) + 1,
                        "language": meta.pop("language"), "promptSha256": _hash(prompt), "targetSha256": _hash(target),
                        **meta})
        rows[split].append({"messages": [dict(m) for m in prompt] + [{"role": "assistant", "content": target}]})

    def targeted(row: dict[str, Any]) -> dict[str, Any]:  # only targeted (W8 v3) rows carry the key
        return {"targeted": row["targeted"]} if "targeted" in row else {}

    for source in sorted(sources, key=lambda s: s["sourceId"]):
        sample, split = source["sample"], source["split"]
        add(split, "usecase", source, build_usecase_messages(sample["requirements"]),
            _target(sample["usecase"], "usecase", source["sourceId"]), language=sample["language"],
            testSlice=source.get("testSlice"), **targeted(source))
        add(split, "class", source, build_class_messages(sample["requirements"], sample["usecase"]),
            _target(sample["class"], "class", source["sourceId"]), language=sample["language"],
            testSlice=source.get("testSlice"), **targeted(source))
    by_source = {s["sourceId"]: s for s in sources}
    for edit in sorted(edits, key=lambda e: e["recordId"]):
        reason = ("no-instruction" if not edit.get("instruction") else "stale" if "staleAfterCuration" in edit
                  else "review" if not edit.get("review", {}).get("ok")
                  else "instruction-check" if instruction_problem(edit, edit["instruction"]) else None)
        if reason:
            excluded[f"edit:{reason}"] += 1
            continue
        source = by_source[edit["sourceId"]]
        if source["split"] != edit["split"]:
            raise ValueError(f"{edit['recordId']}: derived record left its source's split")
        add(edit["split"], "edit", source, build_edit_messages(edit["requirements"], edit["current"], edit["instruction"]),
            _target(edit["target"], edit["diagram"], edit["recordId"]), language=edit["language"],
            recordId=edit["recordId"], diagram=edit["diagram"], op=edit["op"], family=edit["family"], **targeted(edit))
    for repair in sorted(repairs, key=lambda r: r["recordId"]):
        reason = ("stale" if "staleAfterCuration" in repair
                  else "review" if repair["mode"] == "semantic" and not repair.get("review", {}).get("ok") else None)
        if reason:
            excluded[f"repair:{reason}"] += 1
            continue
        source = by_source[repair["sourceId"]]
        if source["split"] != repair["split"]:
            raise ValueError(f"{repair['recordId']}: derived record left its source's split")
        add(repair["split"], "repair", source, build_repair_messages(repair["requirements"], repair["current"], repair["errors"]),
            _target(repair["target"], repair["diagram"], repair["recordId"]), language=repair["language"],
            recordId=repair["recordId"], diagram=repair["diagram"], mode=repair["mode"], faults=repair["faults"],
            **targeted(repair))

    output_dir.mkdir(parents=True)
    for split in SPLITS:
        _write_jsonl(output_dir / f"{split}.jsonl", rows[split])
    _write_jsonl(output_dir / "records.jsonl", records)
    files = {name: {"sha256": _sha256(output_dir / name), "bytes": (output_dir / name).stat().st_size}
             for name in [f"{s}.jsonl" for s in SPLITS] + ["records.jsonl"]}
    source_manifest = json.loads((dataset_dir / "manifest.json").read_text(encoding="utf-8"))
    derived_manifest = json.loads((dataset_dir / "derived" / "manifest.json").read_text(encoding="utf-8"))
    manifest = {
        "datasetVersion": version,
        "releaseTool": "release_v1",
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "schemaVersion": SCHEMA_VERSION,
        "promptVersion": PROMPT_VERSION,
        "format": "chat messages; system/user from uml_schema.prompts, assistant = canonical IR JSON",
        "tasks": ["usecase", "class", "edit", "repair"],
        "counts": {split: dict(sorted(Counter(r["task"] for r in records if r["split"] == split).items())) for split in SPLITS},
        "totals": {"records": len(records), **dict(Counter(r["task"] for r in records))},
        "languages": dict(Counter(r["language"] for r in records)),
        "excludedDerived": dict(sorted(excluded.items())),
        "sources": {
            "candidateSourcesSha256": source_manifest["sourcesSha256"],
            "splits": {k: (v["total"] if isinstance(v, dict) else v) for k, v in source_manifest["splits"].items()},
            "testReview": source_manifest.get("testReview"),
            "curations": source_manifest.get("curations", []),
            "derivedSeed": derived_manifest["seed"],
            "judging": "train/val/test sources: two keys (Codex + Claude); derived records: Claude light review "
                       "(Codex paused 2026-10-12)"
                       + ("; targeted sources: single judge (Claude, --only-judge claude)"
                          if "targeted" in source_manifest else ""),
            **({"targeted": source_manifest["targeted"]} if "targeted" in source_manifest else {}),
            **({"derivedTargeted": derived_manifest["targeted"]} if "targeted" in derived_manifest else {}),
        },
        "files": files,
    }
    _atomic_json(output_dir / "manifest.json", manifest)
    return manifest


__all__ = ["build_release_v1"]
