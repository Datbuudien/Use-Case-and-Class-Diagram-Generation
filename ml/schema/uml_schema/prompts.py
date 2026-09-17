"""Deterministic prompt builders shared by training, evaluation and inference."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from functools import lru_cache
from importlib import metadata, resources
from pathlib import Path
from string import Template
from typing import Any, Literal, TypedDict

from pydantic import BaseModel

from .models import ClassDiagram, UseCaseDiagram

Task = Literal["usecase", "class", "edit", "repair"]
DiagramType = Literal["usecase", "class"]


class Message(TypedDict):
    role: Literal["system", "user"]
    content: str


def _load_spec() -> dict[str, Any]:
    source = resources.files("uml_prompt_source").joinpath("prompt_spec.json")
    with source.open(encoding="utf-8") as handle:
        spec = json.load(handle)
    required = {"promptVersion", "noThinkDirective", "systemTemplate", "tasks"}
    if set(spec) != required or set(spec["tasks"]) != {"usecase", "class", "edit", "repair"}:
        raise RuntimeError("canonical prompt_spec.json has an unexpected shape")
    return spec


_SPEC = _load_spec()
PROMPT_VERSION = str(_SPEC["promptVersion"])
QWEN_NO_THINK_DIRECTIVE = str(_SPEC["noThinkDirective"])

_POLICY_START = "<!-- PROMPT_POLICY_START -->"
_POLICY_END = "<!-- PROMPT_POLICY_END -->"


def _distribution_readme() -> str:
    readme = Path(__file__).resolve().parents[1] / "README.md"
    if readme.is_file():
        return readme.read_text(encoding="utf-8")
    payload = metadata.metadata("uml_schema").get_payload()
    if not isinstance(payload, str):
        raise RuntimeError("uml_schema package metadata does not contain README policy")
    return payload


@lru_cache(maxsize=1)
def modelling_policy() -> str:
    """Return the canonical prompt policy marked in ``ml/schema/README.md``."""

    readme = _distribution_readme()
    try:
        policy = readme.split(_POLICY_START, 1)[1].split(_POLICY_END, 1)[0].strip()
    except IndexError as error:
        raise RuntimeError("README prompt-policy markers are missing") from error
    if not policy:
        raise RuntimeError("README prompt policy is empty")
    return policy


def _json_value(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json", by_alias=True, exclude_none=True)
    return value


def _stable_json(value: Any) -> str:
    return json.dumps(
        _json_value(value),
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _xml_text(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _required_text(name: str, value: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a string")
    if not value.strip():
        raise ValueError(f"{name} must not be blank")
    return value


def _diagram_type(
    diagram: Any,
    errors: Sequence[Mapping[str, Any]] | None = None,
) -> DiagramType:
    value = _json_value(diagram)
    if not isinstance(value, Mapping):
        raise TypeError("current_diagram must be a mapping or Pydantic model")
    is_usecase = bool({"system", "actors", "useCases"}.intersection(value))
    is_class = "classes" in value
    if is_usecase != is_class:
        return "usecase" if is_usecase else "class"
    error_paths = [str(error.get("path", "")) for error in errors or ()]
    has_usecase_path = any(path == "usecase" or path.startswith("usecase.") for path in error_paths)
    has_class_path = any(path == "class" or path.startswith("class.") for path in error_paths)
    if has_usecase_path != has_class_path:
        return "usecase" if has_usecase_path else "class"
    raise ValueError("cannot determine a unique diagram type from current_diagram or errors")


@lru_cache(maxsize=2)
def _schema_json(diagram_type: DiagramType) -> str:
    model = UseCaseDiagram if diagram_type == "usecase" else ClassDiagram
    return _stable_json(model.model_json_schema(by_alias=True))


def _system_message(task: Task, diagram_type: DiagramType) -> str:
    task_spec = _SPEC["tasks"][task]
    diagram_label = "Use Case Diagram" if diagram_type == "usecase" else "Class Diagram"
    task_instruction = Template(task_spec["instruction"]).substitute(
        diagram_label=diagram_label
    )
    return Template(_SPEC["systemTemplate"]).substitute(
        task_instruction=task_instruction,
        diagram_label=diagram_label,
        schema_json=_xml_text(_schema_json(diagram_type)),
        modelling_policy=_xml_text(modelling_policy()),
    )


def _messages(task: Task, target_type: DiagramType, **values: str) -> list[Message]:
    user = Template(_SPEC["tasks"][task]["userTemplate"]).substitute(
        **values,
        no_think=QWEN_NO_THINK_DIRECTIVE,
    )
    return [
        {"role": "system", "content": _system_message(task, target_type)},
        {"role": "user", "content": user},
    ]


def build_usecase_messages(requirements: str) -> list[Message]:
    """Build requirements → full Use Case Diagram messages."""

    return _messages(
        "usecase",
        "usecase",
        requirements=_xml_text(_required_text("requirements", requirements)),
    )


def build_class_messages(requirements: str, usecase_diagram: Any) -> list[Message]:
    """Build requirements + Use Case Diagram → full Class Diagram messages."""

    if _diagram_type(usecase_diagram) != "usecase":
        raise ValueError("usecase_diagram must be a Use Case Diagram")
    return _messages(
        "class",
        "class",
        requirements=_xml_text(_required_text("requirements", requirements)),
        usecase_diagram=_xml_text(_stable_json(usecase_diagram)),
    )


def build_edit_messages(
    requirements: str,
    current_diagram: Any,
    instruction: str,
) -> list[Message]:
    """Build full-diagram CRUD edit messages for either supported diagram type."""

    diagram_type = _diagram_type(current_diagram)
    return _messages(
        "edit",
        diagram_type,
        requirements=_xml_text(_required_text("requirements", requirements)),
        diagram_type=diagram_type,
        current_diagram=_xml_text(_stable_json(current_diagram)),
        instruction=_xml_text(_required_text("instruction", instruction)),
    )


def build_repair_messages(
    requirements: str,
    current_diagram: Any,
    errors: Sequence[Mapping[str, Any]],
) -> list[Message]:
    """Build full-diagram repair messages; ``errors`` may be empty for semantic faults."""

    if isinstance(errors, (str, bytes)) or not isinstance(errors, Sequence):
        raise TypeError("errors must be a sequence of error mappings")
    if any(not isinstance(error, Mapping) for error in errors):
        raise TypeError("every error must be a mapping")
    diagram_type = _diagram_type(current_diagram, errors)
    return _messages(
        "repair",
        diagram_type,
        requirements=_xml_text(_required_text("requirements", requirements)),
        diagram_type=diagram_type,
        current_diagram=_xml_text(_stable_json(current_diagram)),
        errors=_xml_text(_stable_json(list(errors))),
    )


__all__ = [
    "Message",
    "PROMPT_VERSION",
    "QWEN_NO_THINK_DIRECTIVE",
    "build_class_messages",
    "build_edit_messages",
    "build_repair_messages",
    "build_usecase_messages",
    "modelling_policy",
]
