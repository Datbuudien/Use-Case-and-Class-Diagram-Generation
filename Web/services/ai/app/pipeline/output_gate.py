"""Strict acceptance of a model answer: exactly one JSON object, nothing around it, no non-IR fields.

The rules and error codes are those of the gate the dataset was built and the model evaluated with
(ml/data-pipeline/pipeline/validation.py: strict_json_object, _forbidden_paths). That module is
not part of the installed uml_schema package, so it is mirrored here; tests/test_output_gate.py runs both on the
same inputs and fails on any difference. Nothing is ever extracted from prose or fixed up with a JSON repairer: what
the model must produce is the diagram and only the diagram.
"""

from __future__ import annotations

import json
from typing import Any

# Keys that only ever appear in what the model must not produce: a change summary, an action/patch envelope, layout.
FORBIDDEN_KEYS = frozenset({"summary", "changes", "changeLog", "actions", "patch", "layout", "x", "y", "w", "h"})


class OutputRejected(ValueError):
    def __init__(self, code: str, message: str, errors: list[dict[str, Any]] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.errors = errors or [{"code": code, "path": "", "message": message}]


def strict_json_object(text: str) -> dict[str, Any]:
    if not isinstance(text, str) or not text:
        raise OutputRejected("output.empty", "model output is empty")
    if text != text.strip():
        raise OutputRejected("output.prose", "leading or trailing text is forbidden")
    if not text.startswith("{") or not text.endswith("}"):
        raise OutputRejected("output.prose", "output must be exactly one JSON object")
    try:
        value = json.loads(text)
    except json.JSONDecodeError as error:
        raise OutputRejected("output.invalid_json", f"invalid JSON at character {error.pos}") from error
    if not isinstance(value, dict):
        raise OutputRejected("output.not_object", "output must be a JSON object")
    return value


def forbidden_paths(value: Any, path: str = "") -> list[str]:
    found: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = f"{path}.{key}" if path else str(key)
            if key in FORBIDDEN_KEYS:
                found.append(child_path)
            found.extend(forbidden_paths(child, child_path))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(forbidden_paths(child, f"{path}.{index}" if path else str(index)))
    return found


def accept(text: str, *, max_bytes: int) -> dict[str, Any]:
    """The answer as a JSON object, or OutputRejected."""

    if len(text.encode("utf-8")) > max_bytes:
        raise OutputRejected("output.too_large", f"output is larger than {max_bytes} bytes")
    value = strict_json_object(text)
    forbidden = forbidden_paths(value)
    if forbidden:
        raise OutputRejected(
            "output.forbidden_field",
            f"non-IR fields are forbidden: {', '.join(forbidden)}",
            [
                {"code": "output.forbidden_field", "path": path, "message": "field is outside semantic IR"}
                for path in forbidden
            ],
        )
    return value
