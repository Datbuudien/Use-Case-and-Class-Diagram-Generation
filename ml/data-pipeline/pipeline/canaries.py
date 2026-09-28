"""Deterministic lint-clean semantic canaries with private answer keys."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

from uml_schema import plantuml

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
        removed_id = str(usecase["useCases"][-1]["id"])
        usecase["useCases"] = usecase["useCases"][:-1]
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
            {"name": name, "type": "Integer", "visibility": "private", "isDerived": True}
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


def _verified_legacy(legacy_dir: Path) -> list[dict[str, Any]]:
    manifest = json.loads((legacy_dir / "manifest.json").read_text(encoding="utf-8"))
    reviewed = {
        str(row["sampleId"]): row
        for row in (
            json.loads(line)
            for line in (legacy_dir / "ai-review-decisions.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
        if row.get("type") == "sample" and row.get("decision") == "accept"
    }
    samples = []
    for row in manifest["samples"]:
        sample_id = str(row["sampleId"])
        if sample_id not in reviewed:
            continue
        path = legacy_dir / str(row["path"])
        if hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
            raise ValueError(f"legacy sample hash drift: {sample_id}")
        sample = validate_sample(json.loads(path.read_text(encoding="utf-8")))
        if reviewed[sample_id].get("sampleSha256") != row["sha256"]:
            raise ValueError(f"legacy audit hash drift: {sample_id}")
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
) -> Path:
    private_root = private_root.resolve()
    for forbidden in (worker_workspace_root.resolve(), run_tree.resolve()):
        if private_root == forbidden or private_root.is_relative_to(forbidden) or forbidden.is_relative_to(private_root):
            raise ValueError("canary private root must be disjoint from run tree and worker workspace")
    private_root.mkdir(parents=True, exist_ok=True)
    legacy = _verified_legacy(legacy_dir)
    defects = []
    used_pairs: set[tuple[str, str]] = set()
    family_index = 0
    attempts = 0
    while len(defects) < defect_count and attempts < len(legacy) * len(FAMILIES) * 3:
        family, rubric = FAMILIES[family_index % len(FAMILIES)]
        source = legacy[(family_index // len(FAMILIES) + attempts) % len(legacy)]
        pair = (str(source["id"]), family)
        attempts += 1
        family_index += 1
        if pair in used_pairs:
            continue
        injected = _inject(source, family)
        if injected is None:
            continue
        used_pairs.add(pair)
        defects.append(
            {
                "bankId": "can-" + digest([seed, len(defects), source["id"], family])[:24],
                "kind": "defect",
                "family": family,
                "expectedRubric": rubric,
                "sourceId": source["id"],
                "sample": injected,
            }
        )
    if len(defects) != defect_count:
        raise RuntimeError(f"could build only {len(defects)} of {defect_count} defect canaries")
    split = json.loads((samples_dir / "split_manifest.json").read_text(encoding="utf-8"))
    clean_sources = [
        validate_sample(json.loads((samples_dir / f"{sample_id}.json").read_text(encoding="utf-8")))
        for sample_id in split["few_shot"]
    ]
    clean_sources.extend(legacy)
    clean = []
    seen = set()
    for sample in clean_sources:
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
    if len(clean) != clean_count:
        raise RuntimeError("not enough verified clean controls")
    path = private_root / "canary-bank.json"
    value = {"version": 1, "seed": seed, "entries": defects + clean}
    if path.is_file() and json.loads(path.read_text(encoding="utf-8")) != value:
        raise ValueError("existing canary bank differs")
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
