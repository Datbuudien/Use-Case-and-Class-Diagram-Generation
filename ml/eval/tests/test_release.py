from __future__ import annotations

import json

from uml_eval.release import aggregate, facts, parse_output, score_record

CURRENT = {
    "schemaVersion": "1.2",
    "classes": [
        {"id": "c1", "name": "Order", "kind": "class", "isAbstract": False,
         "attributes": [{"name": "total", "type": "double", "visibility": "private"}], "methods": []},
        {"id": "c2", "name": "Customer", "kind": "class", "isAbstract": False,
         "attributes": [{"name": "email", "type": "String", "visibility": "private"}], "methods": []},
    ],
    "relations": [{"id": "e1", "type": "association", "from": "c2", "to": "c1",
                   "fromMultiplicity": "1", "toMultiplicity": "0..*"}],
    "constraints": [],
}


def _target() -> dict:
    target = json.loads(json.dumps(CURRENT))
    target["classes"][0]["attributes"].append({"name": "placedAt", "type": "DateTime", "visibility": "private"})
    return target


def _messages(current: dict, target: dict) -> list[dict]:
    escaped = json.dumps(current).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    user = f"<requirements>\nx\n</requirements>\n<current_diagram>\n{escaped}\n</current_diagram>\n<instruction>\ny\n</instruction>"
    return [{"role": "system", "content": "s"}, {"role": "user", "content": user},
            {"role": "assistant", "content": json.dumps(target)}]


META = {"line": 1, "task": "edit", "diagram": "class", "language": "en", "op": "create"}


def test_parse_output_separates_strict_and_wrapped_json() -> None:
    assert parse_output('{"a": 1}') == ({"a": 1}, True)
    assert parse_output('Here:\n```json\n{"a": 1}\n```') == ({"a": 1}, False)
    assert parse_output("no json") == (None, False)
    assert parse_output("[1, 2]") == (None, False)


def test_facts_ignore_ids() -> None:
    renumbered = json.loads(json.dumps(CURRENT).replace('"c1"', '"c9"'))
    assert facts(renumbered) == facts(CURRENT)


def test_correct_edit_scores_one_and_keeps_everything() -> None:
    target = _target()
    row = score_record(META, {"messages": _messages(CURRENT, target)}, json.dumps(target))
    assert row["exact"] and row["jsonStrict"] and not row["forbiddenOutput"]
    assert row["changes"]["f1"] == 1.0 and row["untouchedKept"] == 1.0


def test_partial_edit_by_hand() -> None:
    # gold change: +placedAt (1). Prediction adds placedAt AND wrongly deletes Customer.email:
    # predicted changes = {+placedAt, -email} -> tp 1, predicted 2, gold 1 -> P 0.5, R 1.0, F1 2/3.
    # untouched facts (in both current and target): node Order, node Customer, total, email, relation = 5;
    # the prediction keeps 4 of them -> untouchedKept 0.8.
    target = _target()
    wrong = json.loads(json.dumps(target))
    wrong["classes"][1]["attributes"] = []
    row = score_record(META, {"messages": _messages(CURRENT, target)}, json.dumps(wrong))
    assert row["changes"]["tp"] == 1 and row["changes"]["predicted"] == 2 and row["changes"]["gold"] == 1
    assert abs(row["changes"]["f1"] - 2 / 3) < 1e-9
    assert abs(row["untouchedKept"] - 0.8) < 1e-9
    assert not row["exact"]


def test_missing_answer_counts_as_no_change_and_aggregates_micro() -> None:
    target = _target()
    missing = score_record(META, {"messages": _messages(CURRENT, target)}, None)
    assert not missing["answered"] and missing["changes"]["tp"] == 0 and missing["changes"]["gold"] == 1
    right = score_record(META, {"messages": _messages(CURRENT, target)}, json.dumps(target))
    summary = aggregate([missing, right])
    assert summary["exact"] == 0.5
    assert summary["changes"]["tp"] == 1 and summary["changes"]["gold"] == 2  # micro: 1 of 2 gold changes found


def test_malformed_relation_counts_as_a_wrong_prediction() -> None:
    from uml_eval.metrics import score_ir

    # W10.3 one-stage answer (test line 54): valid JSON with class objects inside "relations"
    broken = json.loads(json.dumps(CURRENT))
    broken["relations"] = CURRENT["relations"] + [{"id": "14", "name": "LeaveBalance", "kind": "class",
                                                   "isAbstract": False, "attributes": [], "methods": []}]
    empty = {"actors": [], "useCases": [], "relations": [], "constraints": []}
    scored = score_ir({"usecase": empty, "class": broken}, {"usecase": empty, "class": CURRENT})
    gold = len(CURRENT["relations"])
    assert scored["classRelationsTyped"]["tp"] == gold
    assert scored["classRelationsTyped"]["predicted"] == gold + 1
    row = score_record(META, {"messages": _messages(CURRENT, broken)}, json.dumps(broken))
    assert row["jsonStrict"] and not row["schemaValid"]


def test_reversed_association_is_the_same_relation() -> None:
    from uml_eval.metrics import score_ir

    reversed_ = json.loads(json.dumps(CURRENT))
    reversed_["relations"] = [{"id": "e1", "type": "association", "from": "c1", "to": "c2",
                               "fromMultiplicity": "0..*", "toMultiplicity": "1"}]
    assert facts(reversed_) == facts(CURRENT)
    empty = {"actors": [], "useCases": [], "relations": [], "constraints": []}
    scored = score_ir({"usecase": empty, "class": reversed_}, {"usecase": empty, "class": CURRENT})
    assert scored["classRelationsTyped"]["f1"] == 1.0
    wrong_side = json.loads(json.dumps(reversed_))
    wrong_side["relations"][0]["fromMultiplicity"], wrong_side["relations"][0]["toMultiplicity"] = "1", "0..*"
    assert facts(wrong_side) != facts(CURRENT)  # same direction swap but multiplicities on the wrong ends
