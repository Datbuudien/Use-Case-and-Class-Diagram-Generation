"""Deterministic fixes, one by one."""

from __future__ import annotations

import copy

from uml_schema import lint_class

from app.pipeline import autofix
from app.pipeline.validate import judge
from tests.model_fakes import class_ir, usecase_ir


def test_enum_dependency_added_with_the_next_free_id():
    diagram = class_ir()
    diagram["relations"] = [r for r in diagram["relations"] if r["id"] != "e5"]
    assert "enum-dependency" in {e["code"] for e in lint_class(diagram)}
    fixed, fixes = autofix.enum_dependencies(diagram)
    assert fixes == ["enum-dependency:add:e5:c4->c6"]
    assert lint_class(fixed) == []


def test_enum_dependency_without_attribute_is_removed_with_its_constraints():
    diagram = class_ir()
    diagram["relations"].append({"id": "e6", "type": "dependency", "from": "c1", "to": "c6"})
    diagram["constraints"].append({"id": "k14", "target": "e6", "category": "invariant", "text": "x"})
    fixed, fixes = autofix.enum_dependencies(diagram)
    assert fixes == ["enum-dependency:remove:e6"]
    assert fixed == class_ir()


def test_valid_class_diagram_is_left_alone():
    diagram = class_ir()
    fixed, fixes = autofix.enum_dependencies(diagram)
    assert (fixed, fixes) == (diagram, [])


def test_cascade_drops_only_dependants_of_deleted_elements():
    current = usecase_ir()
    edited = copy.deepcopy(current)
    edited["useCases"] = [u for u in edited["useCases"] if u["id"] != "uc4"]
    # A typo'd reference to an id that never existed is not the cascade's business.
    edited["relations"].append({"id": "r8", "type": "association", "from": "a1", "to": "uc99"})
    fixed, fixes = autofix.cascade_deletes("usecase", current, edited)
    dropped = {r["id"] for r in edited["relations"]} - {r["id"] for r in fixed["relations"]}
    assert dropped == {"r3", "r4", "r7"}
    assert [k["id"] for k in fixed["constraints"]] == ["k2"]
    assert sorted(fixes) == [
        "cascade:constraint:k1",
        "cascade:relation:r3",
        "cascade:relation:r4",
        "cascade:relation:r7",
    ]
    assert any(r["id"] == "r8" for r in fixed["relations"])


def test_cascade_follows_deleted_relations_to_their_constraints():
    current = class_ir()
    current["constraints"].append({"id": "k14", "target": "e2", "category": "invariant", "text": "at most 5"})
    edited = copy.deepcopy(current)
    edited["relations"] = [r for r in edited["relations"] if r["id"] != "e2"]
    fixed, fixes = autofix.cascade_deletes("class", current, edited)
    assert fixes == ["cascade:constraint:k14"]
    assert all(k["target"] != "e2" for k in fixed["constraints"])


def test_cascade_tolerates_malformed_answers():
    fixed, fixes = autofix.cascade_deletes("class", class_ir(), {"classes": "nope", "relations": [1, None]})
    assert fixes == []
    assert fixed["relations"] == [1, None]


def test_ambiguous_generated_ids_are_left_for_repair():
    diagram = usecase_ir()
    diagram["relations"][0]["id"] = "rel1"
    diagram["relations"][1]["id"] = "rel1"
    verdict = judge("usecase", diagram, autofix_enabled=True, normalize_ids=True)
    assert verdict.fixes == []
    assert not verdict.ok
    assert {e["code"] for e in verdict.errors} == {"schema"}


def test_autofix_can_be_turned_off():
    diagram = class_ir()
    diagram["relations"] = [r for r in diagram["relations"] if r["id"] != "e5"]
    verdict = judge("class", diagram, autofix_enabled=False)
    assert verdict.fixes == []
    assert "enum-dependency" in {e["code"] for e in verdict.errors}
