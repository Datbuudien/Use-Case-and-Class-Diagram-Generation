from __future__ import annotations

import json
from pathlib import Path

import pytest
from uml_schema import lint_class, lint_usecase

from pipeline.derive import (
    OPS, align_after, make_edit, make_semantic_repair, make_structural_repair, remove_element, renumber, structured_diff,
)
from pipeline.derive_review import instruction_problem

SAMPLES = Path(__file__).resolve().parents[3] / "ml" / "schema" / "samples"
LINT = {"usecase": lint_usecase, "class": lint_class}


def _sample(sample_id: str = "sample_003") -> dict:
    return json.loads((SAMPLES / f"{sample_id}.json").read_text(encoding="utf-8"))


def test_renumber_is_contiguous_and_align_keeps_ids_and_leaves_gaps() -> None:
    d = _sample()["class"]
    gapped = remove_element(d, "class", d["classes"][1]["id"])
    numbered, mapping = renumber(gapped, "class")
    assert [c["id"] for c in numbered["classes"]] == [f"c{i}" for i in range(1, len(numbered["classes"]) + 1)]
    after = align_after(d, "class", mapping)  # d has the removed class back: it is new for the numbered diagram
    new_ids = {c["id"] for c in after["classes"]} - {c["id"] for c in numbered["classes"]}
    assert new_ids == {f"c{len(numbered['classes']) + 1}"}
    shrunk = align_after(remove_element(gapped, "class", gapped["classes"][0]["id"]), "class", mapping)
    assert "c1" not in {c["id"] for c in shrunk["classes"]}  # a deleted element leaves a gap


def test_cascade_removes_dependent_relations_and_constraints() -> None:
    d = _sample()["usecase"]
    victim = d["useCases"][0]["id"]
    out = remove_element(d, "usecase", victim)
    assert all(victim not in (r["from"], r["to"]) for r in out["relations"])
    gone = {r["id"] for r in d["relations"]} - {r["id"] for r in out["relations"]}
    assert all(k["target"] not in gone | {victim} for k in out["constraints"])


@pytest.mark.parametrize("kind", ["usecase", "class"])
@pytest.mark.parametrize("op", OPS)
def test_every_cell_builds_lint_clean_bounded_pairs(kind: str, op: str) -> None:
    built = [make_edit(_sample(s)[kind], kind, op, fam, "t") for s in ("sample_001", "sample_003", "sample_007")
             for fam in (("node", "constraint") if kind == "usecase" else ("node", "member", "relation", "constraint"))]
    built = [b for b in built if b is not None]
    assert built, (kind, op)
    for pair in built:
        assert not LINT[kind](pair.before) and not LINT[kind](pair.after)
        assert structured_diff(pair.before, pair.after, kind)
        assert pair.changes and pair.before != pair.after


def test_repairs_structural_errors_are_exact_lint_and_semantic_are_lint_clean() -> None:
    sample = _sample("sample_007")
    case = make_structural_repair(sample["class"], "class", "t", 2)
    assert case is not None and case.errors == lint_class(case.broken) and len(case.faults) == 2
    assert case.target == sample["class"]
    semantic = make_semantic_repair(sample, "usecase", "t")
    assert semantic is not None and not lint_usecase(semantic.broken) and semantic.errors == []
    assert "unsupported" not in json.dumps(semantic.broken).lower()


def test_instruction_check_requires_every_changed_name_and_no_ids() -> None:
    edit = {"changes": [{"name": "Order", "mentions": ["Payment"]}]}
    assert instruction_problem(edit, "Add a payment link to Order.") is None
    assert "missing" in instruction_problem(edit, "Add a link to Order.")
    assert instruction_problem(edit, "Link Order to Payment (c3).") == "mentions an id"
