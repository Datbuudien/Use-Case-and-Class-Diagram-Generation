"""Deterministic lint-clean semantic canaries with private answer keys."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

from uml_schema import lint, plantuml

from .agent_assets import stable_json
from .provenance import digest
from .review_contract import ReviewPacket, Verdict, build_review_packet
from .storage import _atomic_json
from .validation import validate_sample


FAMILIES: tuple[tuple[str, str], ...] = (
    ("invented_class", "R2"),
    ("missing_stated_usecase", "R1"),
    ("multiplicity_against_rule", "R4"),
    ("aggregation_composition_swap", "R4"),
    ("inverted_include_extend", "R3"),
    ("unsupported_actor", "R2"),
    ("unjustified_derived_attribute", "R5"),
    ("unsupported_method", "R2"),
)


def _next_id(values: list[dict[str, Any]], prefix: str) -> str:
    used = {int(str(row["id"])[len(prefix) :]) for row in values if str(row["id"]).startswith(prefix)}
    number = 1
    while number in used:
        number += 1
    return f"{prefix}{number}"


def _inject(sample: dict[str, Any], family: str) -> dict[str, Any] | None:
    value = copy.deepcopy(sample)
    usecase = value["usecase"]
    class_diagram = value["class"]
    if family == "invented_class":
        count = len(class_diagram["classes"])
        limit = {"small": 7, "medium": 14, "large": 25}[value["size"]]
        if count >= limit:
            return None
        class_diagram["classes"].append(
            {
                "id": _next_id(class_diagram["classes"], "c"),
                "name": "UnsupportedAnalyticsProfile",
                "kind": "class",
                "isAbstract": False,
                "attributes": [],
                "methods": [],
            }
        )
    elif family == "missing_stated_usecase":
        if len(usecase["useCases"]) < 2:
            return None
        # Remove a stated user goal: a use case a primary actor pursues directly, outside any include/extend.
        # System-consequence use cases (e.g. "Void Payment" linked only to a gateway) are not stated goals.
        primary = {str(row["id"]) for row in usecase["actors"] if row.get("kind", "primary") == "primary"}
        pursued = {
            str(row["to"]) for row in usecase["relations"] if row["type"] == "association" and str(row["from"]) in primary
        }
        linked = {
            str(end)
            for row in usecase["relations"]
            if row["type"] in {"include", "extend"}
            for end in (row["from"], row["to"])
        }
        candidates = [row for row in usecase["useCases"] if str(row["id"]) in pursued - linked]
        if not candidates:
            return None
        removed_id = str(candidates[-1]["id"])
        usecase["useCases"] = [row for row in usecase["useCases"] if str(row["id"]) != removed_id]
        removed_relations = {
            str(row["id"])
            for row in usecase["relations"]
            if row["from"] == removed_id or row["to"] == removed_id
        }
        usecase["relations"] = [row for row in usecase["relations"] if row["id"] not in removed_relations]
        usecase["constraints"] = [
            row for row in usecase["constraints"] if row["target"] not in {removed_id, *removed_relations}
        ]
    elif family == "multiplicity_against_rule":
        relation = next(
            (row for row in class_diagram["relations"] if row["type"] in {"association", "aggregation", "composition"}),
            None,
        )
        if relation is None:
            return None
        relation["toMultiplicity"] = "0..*" if relation.get("toMultiplicity") != "0..*" else "1"
    elif family == "aggregation_composition_swap":
        relation = next((row for row in class_diagram["relations"] if row["type"] == "composition"), None)
        if relation is not None:
            relation["type"] = "aggregation"
        else:
            relation = next(
                (
                    row
                    for row in class_diagram["relations"]
                    if row["type"] == "aggregation" and row.get("fromMultiplicity") in {"1", "0..1"}
                ),
                None,
            )
            if relation is None:
                return None
            relation["type"] = "composition"
    elif family == "inverted_include_extend":
        relation = next((row for row in usecase["relations"] if row["type"] in {"include", "extend"}), None)
        if relation is None:
            return None
        relation["from"], relation["to"] = relation["to"], relation["from"]
    elif family == "unsupported_actor":
        actor_id = _next_id(usecase["actors"], "a")
        usecase["actors"].append({"id": actor_id, "name": "Unsupported Auditor", "kind": "secondary"})
        usecase["relations"].append(
            {
                "id": _next_id(usecase["relations"], "r"),
                "type": "association",
                "from": actor_id,
                "to": usecase["useCases"][0]["id"],
            }
        )
    elif family == "unjustified_derived_attribute":
        classifier = next((row for row in class_diagram["classes"] if row["kind"] == "class"), None)
        if classifier is None:
            return None
        name = "unsupportedRiskScore"
        if any(attribute["name"] == name for attribute in classifier["attributes"]):
            return None
        classifier["attributes"].append(
            {"name": name, "type": "int", "visibility": "private", "isDerived": True}
        )
        class_diagram["constraints"].append(
            {
                "id": _next_id(class_diagram["constraints"], "k"),
                "target": classifier["id"],
                "category": "derivation",
                "text": "unsupportedRiskScore is derived from an unspecified external score.",
            }
        )
    elif family == "unsupported_method":
        classifier = next((row for row in class_diagram["classes"] if row["kind"] == "class"), None)
        if classifier is None:
            return None
        name = "exportUnsupportedData"
        if any(method["name"] == name for method in classifier["methods"]):
            return None
        classifier["methods"].append(
            {"name": name, "returnType": "void", "visibility": "public", "params": []}
        )
    else:
        raise ValueError(f"unknown canary family: {family}")
    try:
        return validate_sample(value)
    except Exception:
        return None


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _audited_clean_sources(legacy_dir: Path, clean_audit: Path) -> list[dict[str, Any]]:
    """Legacy samples an audit kept as-is ("keep") or minimally corrected ("curated"), all hash-bound."""

    audit = json.loads(clean_audit.read_text(encoding="utf-8"))
    manifest = json.loads((legacy_dir / "manifest.json").read_text(encoding="utf-8"))
    legacy_rows = {str(row["sampleId"]): row for row in manifest["samples"]}
    samples = []
    for row in audit.get("controls", []):
        sample_id = str(row.get("sampleId"))
        decision = row.get("decision")
        if decision not in {"keep", "curated"}:
            continue
        if row.get("reviewKind") not in {"human", "ai-delegated"} or not row.get("reviewer"):
            raise ValueError(f"clean-control audit row lacks review kind/reviewer: {sample_id}")
        legacy_row = legacy_rows.get(sample_id)
        if legacy_row is None or legacy_row["sha256"] != row.get("sha256"):
            raise ValueError(f"clean-control audit hash drift: {sample_id}")
        legacy_path = legacy_dir / str(legacy_row["path"])
        if _sha256(legacy_path) != legacy_row["sha256"]:
            raise ValueError(f"legacy sample hash drift: {sample_id}")
        if decision == "keep":
            path = legacy_path
        else:
            if not row.get("changes"):
                raise ValueError(f"curated clean control lists no changes: {sample_id}")
            path = clean_audit.parent / str(row.get("curatedPath"))
            if not path.resolve().is_relative_to(clean_audit.parent.resolve()) or not path.is_file():
                raise ValueError(f"curated clean control path is invalid: {sample_id}")
            if _sha256(path) != row.get("curatedSha256"):
                raise ValueError(f"curated clean control hash drift: {sample_id}")
        sample = validate_sample(json.loads(path.read_text(encoding="utf-8")))
        if sample["id"] != sample_id:
            raise ValueError(f"clean control id mismatch: {sample_id}")
        errors = lint(sample)
        if errors:
            raise ValueError(f"clean control is not lint-clean: {sample_id}: {errors}")
        samples.append(sample)
    return samples


def build_canary_bank(
    *,
    legacy_dir: Path,
    samples_dir: Path,
    private_root: Path,
    worker_workspace_root: Path,
    run_tree: Path,
    defect_count: int = 30,
    clean_count: int = 10,
    seed: str = "canary-v1",
    clean_audit: Path | None = None,
    require_clean_count: bool = True,
) -> Path:
    private_root = private_root.resolve()
    for forbidden in (worker_workspace_root.resolve(), run_tree.resolve()):
        if private_root == forbidden or private_root.is_relative_to(forbidden) or forbidden.is_relative_to(private_root):
            raise ValueError("canary private root must be disjoint from run tree and worker workspace")
    private_root.mkdir(parents=True, exist_ok=True)
    split = json.loads((samples_dir / "split_manifest.json").read_text(encoding="utf-8"))
    # Calibration never uses test_seed: clean controls are the few-shot golden samples plus legacy samples an
    # audit kept or minimally curated (hash-bound). Unaudited legacy samples are never used, not even as a
    # defect base, so every defect canary carries exactly the one injected defect.
    clean_sources = [
        validate_sample(json.loads((samples_dir / f"{sample_id}.json").read_text(encoding="utf-8")))
        for sample_id in split["few_shot"]
    ]
    audit_hash = "none"
    if clean_audit is not None and clean_audit.is_file():
        audit_hash = _sha256(clean_audit)[:12]
        clean_sources.extend(_audited_clean_sources(legacy_dir, clean_audit))
    held_out = set(split.get("test_seed", []))
    clean = []
    seen = set()
    for sample in clean_sources:
        if sample["id"] in held_out:
            raise ValueError(f"test_seed sample cannot be a calibration control: {sample['id']}")
        if sample["id"] in seen:
            continue
        seen.add(sample["id"])
        clean.append(
            {
                "bankId": "can-" + digest([seed, "clean", sample["id"]])[:24],
                "kind": "clean",
                "family": None,
                "expectedRubric": None,
                "sourceId": sample["id"],
                "sample": sample,
            }
        )
        if len(clean) == clean_count:
            break
    if require_clean_count and len(clean) != clean_count:
        raise RuntimeError(
            f"only {len(clean)} of {clean_count} clean controls are few-shot or audited; "
            "record the legacy clean-control audit before a full calibration run"
        )
    bases = [entry["sample"] for entry in clean]
    # Build every viable (base, family) pair in the old round-robin order, then reserve one
    # candidate per family before filling the remaining slots.  Stopping at defect_count while
    # injecting can otherwise drop a sparse family (for example include/extend after a curated
    # control removes an internal include relation) even though another clean base supports it.
    candidates: list[tuple[str, str, dict[str, Any]]] = []
    for offset in range(len(bases)):
        for family_index, (family, rubric) in enumerate(FAMILIES):
            source = bases[(family_index + offset) % len(bases)]
            injected = _inject(source, family)
            if injected is None:
                continue
            candidates.append((family, rubric, injected))

    selected: list[tuple[str, str, dict[str, Any]]] = []
    used: set[tuple[str, str]] = set()
    for family, _ in FAMILIES:
        match = next(
            (candidate for candidate in candidates if candidate[0] == family),
            None,
        )
        if match is None:
            raise RuntimeError(f"could not build a canary for defect family {family}")
        selected.append(match)
        used.add((match[2]["id"], family))
    for candidate in candidates:
        key = (candidate[2]["id"], candidate[0])
        if key in used:
            continue
        selected.append(candidate)
        used.add(key)
        if len(selected) == defect_count:
            break

    defects = []
    for family, rubric, injected in selected[:defect_count]:
        source_id = str(injected["id"])
        # Injectors preserve the source sample ID; the opaque bank ID carries no source metadata.
        defects.append(
            {
                "bankId": "can-" + digest([seed, len(defects), source_id, family])[:24],
                "kind": "defect",
                "family": family,
                "expectedRubric": rubric,
                "sourceId": source_id,
                "sample": injected,
            }
        )
    if len(defects) != defect_count:
        raise RuntimeError(f"could build only {len(defects)} of {defect_count} defect canaries")
    value = {"version": 3, "seed": seed, "cleanAudit": audit_hash, "entries": defects + clean}
    # Content-addressed: a changed golden sample, audit or injector yields a new bank file, never an overwrite.
    path = private_root / f"canary-bank-{digest(value)[:16]}.json"
    if not path.is_file():
        _atomic_json(path, value)
    return path


def load_canary_packets(path: Path) -> list[tuple[str, ReviewPacket]]:
    value = json.loads(path.read_text(encoding="utf-8"))
    packets = []
    for entry in value["entries"]:
        sample = entry["sample"]
        packet = build_review_packet(
            seed={key: str(sample[key]) for key in ("domain", "size", "style", "language")},
            requirements=str(sample["requirements"]),
            usecase=sample["usecase"],
            class_diagram=sample["class"],
            usecase_plantuml=plantuml.render(
                "usecase", sample["usecase"], title="Review", subtitle=None, show_ids=True
            ),
            class_plantuml=plantuml.render(
                "class", sample["class"], title="Review", subtitle=None, show_ids=True
            ),
        )
        packets.append((str(entry["bankId"]), packet))
    return packets


def score_canary(verdict: Verdict, *, kind: str, expected_rubric: str | None) -> bool:
    if kind == "clean":
        return verdict.decision == "accept"
    return verdict.decision != "accept" and any(issue.rubric == expected_rubric for issue in verdict.issues)


__all__ = ["FAMILIES", "build_canary_bank", "load_canary_packets", "score_canary"]
