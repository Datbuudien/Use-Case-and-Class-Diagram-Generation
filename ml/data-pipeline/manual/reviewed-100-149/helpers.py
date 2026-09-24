"""Small deterministic builders used by the reviewed candidate generator."""

from __future__ import annotations

from typing import Any


def attr(name: str, type_: str, *, nullable: bool = False) -> dict[str, Any]:
    value: dict[str, Any] = {"name": name, "type": type_, "visibility": "private"}
    if nullable:
        value["isNullable"] = True
    return value


def method(name: str, return_type: str, *params: tuple[str, str]) -> dict[str, Any]:
    return {
        "name": name,
        "returnType": return_type,
        "visibility": "public",
        "params": [{"name": item_name, "type": item_type} for item_name, item_type in params],
    }


def classifier(
    name: str,
    attributes: list[dict[str, Any]],
    methods: list[dict[str, Any]],
    *,
    kind: str = "class",
    literals: list[str] | None = None,
) -> dict[str, Any]:
    value: dict[str, Any] = {
        "id": f"tmp-{name}",
        "name": name,
        "kind": kind,
        "isAbstract": False,
        "attributes": attributes,
        "methods": methods,
    }
    if literals is not None:
        value["literals"] = literals
    return value


def relation(
    from_name: str,
    to_name: str,
    type_: str,
    label: str | None = None,
    from_mult: str | None = None,
    to_mult: str | None = None,
) -> dict[str, Any]:
    value: dict[str, Any] = {
        "id": "tmp-relation",
        "type": type_,
        "fromName": from_name,
        "toName": to_name,
    }
    if from_mult is not None:
        value["fromMultiplicity"] = from_mult
    if to_mult is not None:
        value["toMultiplicity"] = to_mult
    if label is not None:
        value["label"] = label
    return value


def constraint(target_name: str, category: str, text: str) -> dict[str, Any]:
    return {"id": "tmp-constraint", "targetName": target_name, "category": category, "text": text}


def usecase(name: str, description: str) -> dict[str, Any]:
    return {"id": f"tmp-{name}", "name": name, "description": description}


def actor(name: str, kind: str = "primary") -> dict[str, Any]:
    return {"id": f"tmp-{name}", "name": name, "kind": kind}


def uc_relation(from_name: str, to_name: str, type_: str = "association") -> dict[str, Any]:
    return {"id": "tmp-relation", "type": type_, "fromName": from_name, "toName": to_name}


def cls(diagram: dict[str, Any], name: str) -> dict[str, Any]:
    return next(item for item in diagram["classes"] if item["name"] == name)


def add_attrs(item: dict[str, Any], *values: dict[str, Any]) -> None:
    known = {entry["name"] for entry in item["attributes"]}
    item["attributes"].extend(value for value in values if value["name"] not in known)


def set_methods(item: dict[str, Any], *values: dict[str, Any]) -> None:
    item["methods"] = list(values)


def names_for_class_relations(diagram: dict[str, Any]) -> None:
    names = {item["id"]: item["name"] for item in diagram["classes"]}
    for item in diagram["relations"]:
        item["fromName"] = names[item.pop("from")]
        item["toName"] = names[item.pop("to")]
    relation_names = {item["id"]: f"relation:{index}" for index, item in enumerate(diagram["relations"], 1)}
    target_names = names | relation_names
    for item in diagram["constraints"]:
        item["targetName"] = target_names[item.pop("target")]


def canonicalize_class(diagram: dict[str, Any]) -> None:
    class_ids = {item["name"]: f"c{index}" for index, item in enumerate(diagram["classes"], 1)}
    for item in diagram["classes"]:
        item["id"] = class_ids[item["name"]]
    relation_ids: dict[str, str] = {}
    for index, item in enumerate(diagram["relations"], 1):
        relation_id = f"e{index}"
        relation_ids[f"relation:{index}"] = relation_id
        item["id"] = relation_id
        item["from"] = class_ids[item.pop("fromName")]
        item["to"] = class_ids[item.pop("toName")]
    for index, item in enumerate(diagram["constraints"], 1):
        item["id"] = f"k{index}"
        target_name = item.pop("targetName")
        item["target"] = class_ids.get(target_name, relation_ids.get(target_name, target_name))


def names_for_usecase_relations(diagram: dict[str, Any]) -> None:
    names = {item["id"]: item["name"] for item in diagram["actors"] + diagram["useCases"]}
    for item in diagram["relations"]:
        item["fromName"] = names[item.pop("from")]
        item["toName"] = names[item.pop("to")]
    relation_names = {item["id"]: f"relation:{index}" for index, item in enumerate(diagram["relations"], 1)}
    target_names = names | relation_names
    for item in diagram["constraints"]:
        item["targetName"] = target_names[item.pop("target")]


def canonicalize_usecase(diagram: dict[str, Any]) -> None:
    actor_ids = {item["name"]: f"a{index}" for index, item in enumerate(diagram["actors"], 1)}
    usecase_ids = {item["name"]: f"uc{index}" for index, item in enumerate(diagram["useCases"], 1)}
    endpoint_ids = actor_ids | usecase_ids
    for item in diagram["actors"]:
        item["id"] = actor_ids[item["name"]]
    for item in diagram["useCases"]:
        item["id"] = usecase_ids[item["name"]]
    relation_ids: dict[str, str] = {}
    for index, item in enumerate(diagram["relations"], 1):
        relation_id = f"r{index}"
        relation_ids[f"relation:{index}"] = relation_id
        item["id"] = relation_id
        item["from"] = endpoint_ids[item.pop("fromName")]
        item["to"] = endpoint_ids[item.pop("toName")]
    for index, item in enumerate(diagram["constraints"], 1):
        item["id"] = f"k{index}"
        target_name = item.pop("targetName")
        item["target"] = endpoint_ids.get(target_name, relation_ids.get(target_name, target_name))
