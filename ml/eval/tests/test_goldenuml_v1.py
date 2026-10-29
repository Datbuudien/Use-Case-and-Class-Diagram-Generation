from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from uml_eval.goldenuml import PINNED_COMMIT  # noqa: E402
from uml_eval.goldenuml_protocol import (  # noqa: E402
    PinnedRepo,
    check_attributes,
    check_attributes_syn,
    check_class,
    check_inheritance,
    check_relations,
    contains_uml,
    extract,
    load_parser,
    prepare,
    score_case,
    weighted,
    zero_row,
)
from uml_eval.goldenuml_v1 import DEFAULT_CACHE, all_cases_rows, render_ir  # noqa: E402

SAMPLES = Path(__file__).resolve().parents[2] / "schema" / "samples"
CLONE = DEFAULT_CACHE / "text2uml"
no_synonyms = lambda word: frozenset()  # noqa: E731


@pytest.fixture(scope="module")
def parser():
    """The authors' grammar from the pinned GoldenUML commit (GPL-3.0, so it is read from the clone, not vendored)."""

    if not (CLONE / ".git").is_dir():
        pytest.skip("GoldenUML clone missing: py -m uml_eval goldenuml-fetch")
    return load_parser(PinnedRepo(CLONE, PINNED_COMMIT))


# ------------------------------------------------------------------------------------------- authors' metrics


def test_relation_points_and_the_five_point_cap():
    gold = [{"A": '"1"', "B": '"0..*"'}]
    assert check_relations([{"A": '"1"', "B": '"0..*"'}], gold)["score"] == 5
    assert check_relations([{"A": '"1..1"', "B": '"*"'}], gold)["score"] == 5  # 1 == 1..1, * == 0..*
    assert check_relations([{"A": '"0..1"', "B": '"1..*"'}], gold)["score"] == 3  # upper of A, upper of B
    assert check_relations([{"B": '"1"', "A": '"0..*"'}], gold)["score"] == 5  # ends swapped: best alignment
    assert check_relations([{"A": '"1"', "C": '"1"'}], gold) | {"max": 5} == \
        {"score": 0, "precision": 0.0, "recall": 0.0, "f1": 0.0, "max": 5, "n_pred": 1}


def test_relations_are_untyped_and_matched_once():
    gold = [{"A": '"1"', "B": '"1"'}, {"A": '"1"', "B": '"*"'}]
    result = check_relations([{"A": '"1"', "B": '"*"'}], gold)
    assert (result["precision"], result["recall"], result["f1"]) == (1.0, 0.5, 0.67)
    assert result["score"] == 3  # greedy in gold order: the first gold relation takes the prediction for 3 points


def test_unsplittable_multiplicity_scores_zero_as_in_the_authors_code():
    result = check_relations([{"A": '"0..1..2"', "B": '"1"'}], [{"A": '"1"', "B": '"1"'}])
    assert (result["score"], result["f1"], result["n_pred"]) == (0.0, 0.0, 0)


def test_class_attribute_inheritance_sets():
    assert check_class(["A", "B"], ["A", "C"])["f1"] == 0.5
    assert check_class(["a"], ["A"])["f1"] == 0.0  # exact, case-sensitive
    assert check_class([], [])["f1"] == 1.0
    assert check_attributes([("A", "x:int")], [("a", "X:Int")])["f1"] == 1.0  # lower-cased pairs
    assert check_attributes([("A", "x:String")], [("A", "x:int")])["f1"] == 0.0  # the type is part of the pair
    assert check_inheritance([("P", "C")], [("p", "c")])["f1"] == 1.0


def test_synonym_attributes_match_names_only():
    synonyms = {"cost": frozenset({"price", "cost"})}
    syn = lambda word: synonyms.get(word, frozenset())  # noqa: E731
    result = check_attributes_syn([("Item", "price:float"), ("Item", "x:int")], [("Item", "cost:double")], syn)
    assert (result["precision"], result["recall"], result["f1"]) == (0.5, 1.0, 0.67)


def test_weighted_aggregation_and_all_cases_rows():
    rows = [zero_row((2, 1, 0, 0)) | {"f1_class": 1.0, "f1_rel": 1.0, "score_rel": 5, "max_score": 5},
            zero_row((6, 3, 0, 0)) | {"f1_class": 0.5, "score_rel": 0, "max_score": 0}]
    out = weighted(rows)
    assert out["f1_class"] == pytest.approx((2 * 1.0 + 6 * 0.5) / 8)
    assert out["f1_rel"] == pytest.approx(1 / 4)
    assert out["score_relative"] == 1.0  # a failed case adds 0 to the maximum
    assert out["f1_attr_naive"] is None  # no gold attributes
    scored = {"a": rows[0] | {"status": "scored"}, "b": {"status": "skipped"}}
    every = all_cases_rows(scored, {"a": (2, 1, 0, 0), "b": (6, 3, 0, 0), "c": (1, 1, 0, 0)})
    assert [r["max_score"] for r in every] == [5, 15, 5]
    assert weighted(every)["score_relative"] == pytest.approx(5 / 25)


# ------------------------------------------------------------------------------------------- clean-up + parsing


def test_prepare_follows_the_authors_clean_up():
    text = "```plantuml\n@startuml\nclass A { int x, String y }\n@enduml\n```"
    assert prepare(text, None) == "\n@startuml\nclass A {\n  int x\n  String y\n}\n@enduml\n"
    assert prepare("<think>a</think>class A", None) == "@startuml\nclass A\n@enduml"
    assert not contains_uml("Here is the diagram: class A", None)
    assert contains_uml("@startuml\nclass A", None)


def test_position_quirks_of_the_multiplicity_reader(parser):
    got = extract(parser, '@startuml\nA "1" -- "0..1" B\nA --> "0..48" C\nA <|-- D\nA .. E\n@enduml')
    # no multiplicity -> the arrow head token (" " or "<|"), a missing child -> "0..*", far end only -> the class name
    expected = [{"A": '"1"', "B": '"0..1"'}, {"A": " ", "C": "C"}, {"A": "<|", "D": '"0..*"'}, {"A": " ", "E": '"0..*"'}]
    assert sorted(map(str, got.relations)) == sorted(map(str, expected))
    assert got.inheritance == [("A", "D")]


def test_score_case_statuses(parser):
    gold = '@startuml\nclass A {\n  x: int\n}\nclass B\nA "1" -- "*" B\n@enduml'
    assert score_case(parser, gold, "no diagram here", no_synonyms)["status"] == "skipped"
    failed = score_case(parser, gold, "@startuml\nclass A {{{\n@enduml", no_synonyms)
    assert (failed["status"], failed["n_classes"], failed["max_score"]) == ("exception", 2, 0)
    perfect = score_case(parser, gold, gold, no_synonyms)
    assert (perfect["f1_class"], perfect["f1_rel"], perfect["score_rel"], perfect["f1_attr_naive"]) == (1.0, 1.0, 5, 1.0)


# ------------------------------------------------------------------------------------------------- IR rendering


def _diagram(**extra):
    base = {"schemaVersion": "1.2", "constraints": [], "classes": [
        {"id": "c1", "name": "Order", "kind": "class", "isAbstract": False, "methods": [],
         "attributes": [{"name": "id", "type": "UUID", "visibility": "private"},
                        {"name": "MAX", "type": "int", "visibility": "public", "isStatic": True},
                        {"name": "status", "type": "Status", "visibility": "private"}]},
        {"id": "c2", "name": "Item", "kind": "class", "isAbstract": True, "methods": [], "attributes": []},
        {"id": "c3", "name": "Status", "kind": "enum", "isAbstract": False, "methods": [], "attributes": [],
         "literals": ["OPEN", "DONE"]},
        {"id": "c4", "name": "Book", "kind": "class", "isAbstract": False, "methods": [], "attributes": []}],
        "relations": [
            {"id": "e1", "type": "composition", "from": "c1", "to": "c2", "fromMultiplicity": "1",
             "toMultiplicity": "1..*", "label": "items"},
            {"id": "e2", "type": "dependency", "from": "c1", "to": "c3"},
            {"id": "e3", "type": "inheritance", "from": "c4", "to": "c2"},
            {"id": "e4", "type": "association", "from": "Book", "to": "c9"}]}
    return base | extra


def test_render_ir_writes_what_the_protocol_reads(parser):
    text, notes = render_ir(_diagram())
    assert 'Order "1" *-- "1..*" Item' in text and "Item <|-- Book" in text and "Order ..> Status" in text
    assert "abstract class Item" in text and "enum Status {" in text
    assert notes == {"droppedRelations": 1}  # e4: c9 is no class
    got = extract(parser, text)
    assert sorted(got.classes) == ["Book", "Item", "Order"]  # enums are not classes in the protocol
    assert got.attributes == [("Order", "id:UUID"), ("Order", "MAX:int"), ("Order", "status:Status")]
    assert got.inheritance == [("Item", "Book")]
    assert len(got.relations) == 3


def test_render_ir_resolves_names_as_ids_and_drops_ir_conventions():
    diagram = _diagram()
    for item in diagram["classes"]:
        item["id"] = item["name"]  # the one-stage failure of W10 C4: class names as ids
    for relation in diagram["relations"]:
        relation["from"] = {"c1": "Order", "c4": "Book"}.get(relation["from"], relation["from"])
        relation["to"] = {"c2": "Item", "c3": "Status"}.get(relation["to"], relation["to"])
    text, notes = render_ir(diagram, drop_ir_conventions=True)
    assert 'Order "1" *-- "1..*" Item' in text and "Item <|-- Book" in text
    assert "..>" not in text and "id: UUID" not in text and "MAX" not in text and "status: Status" in text
    assert notes == {"droppedIrAttributes": 2, "droppedIrRelations": 1, "droppedRelations": 1}


def test_render_ir_sanitises_names_and_survives_odd_json(parser):
    text, notes = render_ir({"classes": [{"id": "c1", "name": "Order Item", "attributes": [
        {"name": "unit price", "type": "decimal(10,2)"}, {"name": "note"}, "junk"]}, "junk"], "relations": "x"})
    assert notes == {"attributeWithoutName": 1, "attributeWithoutType": 1, "renamedAttributes": 1,
                     "renamedClasses": 1, "renamedTypes": 1}
    assert extract(parser, text).classes == ["Order_Item"]
    assert render_ir([1, 2])[1] == {}


def test_golden_samples_round_trip(parser):
    for path in sorted(SAMPLES.glob("*sample_*.json")):
        diagram = json.loads(path.read_text(encoding="utf-8"))["class"]
        got = extract(parser, render_ir(diagram)[0])
        classes = [c for c in diagram["classes"] if c["kind"] != "enum"]
        assert sorted(got.classes) == sorted(c["name"] for c in classes), path.name
        assert len(got.attributes) == sum(len(c["attributes"]) for c in classes), path.name
        assert len(got.relations) == len(diagram["relations"]), path.name
