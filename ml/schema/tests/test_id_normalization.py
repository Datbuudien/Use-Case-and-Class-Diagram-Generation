from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from uml_schema import ID_NORMALIZER_VERSION, IdNormalizationError, normalize_generated_ids
from uml_schema.models import ClassDiagram, UseCaseDiagram

SAMPLES = Path(__file__).resolve().parents[1] / "samples"


def _diagram(sample_id: str, kind: str) -> dict:
    return json.loads((SAMPLES / f"{sample_id}.json").read_text(encoding="utf-8"))[kind]


def test_all_frozen_diagrams_are_noops_and_input_is_not_mutated() -> None:
    assert ID_NORMALIZER_VERSION == "1.1.0"
    for index in range(1, 12):
        for kind in ("usecase", "class"):
            original = _diagram(f"sample_{index:03d}", kind)
            snapshot = copy.deepcopy(original)
            result = normalize_generated_ids(kind, original)
            assert result.diagram == snapshot
            assert result.changes == ()
            assert original == snapshot


def test_usecase_constraint_prefix_is_repaired_without_domain_changes() -> None:
    diagram = _diagram("sample_001", "usecase")
    diagram["constraints"][0]["id"] = "c1"
    result = normalize_generated_ids("usecase", diagram)
    assert result.diagram["constraints"][0]["id"] == "k1"
    assert result.changes[0].as_dict() == {"path": "constraints[0].id", "before": "c1", "after": "k1"}
    assert diagram["constraints"][0]["id"] == "c1"
    UseCaseDiagram.model_validate(result.diagram)
    assert normalize_generated_ids("usecase", result.diagram).changes == ()


def test_class_relation_prefix_and_constraint_reference_are_repaired() -> None:
    diagram = _diagram("sample_001", "class")
    old_relation = diagram["relations"][0]["id"]
    diagram["relations"][0]["id"] = "rel1"
    diagram["constraints"][0]["target"] = "rel1"
    result = normalize_generated_ids("class", diagram)
    new_relation = result.diagram["relations"][0]["id"]
    assert new_relation == old_relation
    assert result.diagram["constraints"][0]["target"] == new_relation
    assert [(change.path, change.before, change.after) for change in result.changes] == [
        ("relations[0].id", "rel1", new_relation),
        ("constraints[0].target", "rel1", new_relation),
    ]
    ClassDiagram.model_validate(result.diagram)


def test_compound_generated_ids_are_repaired_without_changing_references() -> None:
    diagram = _diagram("sample_001", "class")
    diagram["relations"][0]["id"] = "rel_c3_c4"
    diagram["constraints"][0]["id"] = "con_c1_1"
    diagram["constraints"][0]["target"] = "rel_c3_c4"
    result = normalize_generated_ids("class", diagram)
    assert result.diagram["relations"][0]["id"] == "e1"
    assert result.diagram["constraints"][0]["id"] == "k1"
    assert result.diagram["constraints"][0]["target"] == "e1"
    assert [(change.path, change.before, change.after) for change in result.changes] == [
        ("relations[0].id", "rel_c3_c4", "e1"),
        ("constraints[0].id", "con_c1_1", "k1"),
        ("constraints[0].target", "rel_c3_c4", "e1"),
    ]
    ClassDiagram.model_validate(result.diagram)


def test_duplicate_or_ambiguous_relation_id_fails_closed() -> None:
    duplicate = _diagram("sample_001", "class")
    duplicate["relations"][0]["id"] = "rel_c3_c4"
    duplicate["relations"][1]["id"] = "rel_c3_c4"
    with pytest.raises(IdNormalizationError, match="duplicate malformed"):
        normalize_generated_ids("class", duplicate)

    ambiguous = _diagram("sample_001", "class")
    ambiguous["relations"][0]["id"] = ambiguous["classes"][0]["id"]
    ambiguous["constraints"][0]["target"] = ambiguous["classes"][0]["id"]
    with pytest.raises(IdNormalizationError, match="both a node and a relation"):
        normalize_generated_ids("class", ambiguous)


def test_entity_ids_and_nonmechanical_ids_are_not_guessed() -> None:
    diagram = _diagram("sample_001", "usecase")
    diagram["actors"][0]["id"] = "member"
    diagram["relations"][0]["id"] = "wrong id"
    result = normalize_generated_ids("usecase", diagram)
    assert result.diagram["actors"][0]["id"] == "member"
    assert result.diagram["relations"][0]["id"] == "wrong id"
    assert result.changes == ()
