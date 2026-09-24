"""Strict model-output, sample, leakage and PlantUML gates."""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError
from uml_schema import IdNormalizationError, lint, lint_class, lint_usecase, plantuml
from uml_schema.id_normalization import IdNormalizationResult, normalize_generated_ids
from uml_schema.models import ClassDiagram, Sample, UseCaseDiagram

DiagramType = Literal["usecase", "class"]
FORBIDDEN_KEYS = {"summary", "changes", "changeLog", "actions", "patch", "layout", "x", "y", "w", "h"}


class OutputRejected(ValueError):
    def __init__(
        self,
        code: str,
        message: str,
        errors: list[dict[str, Any]] | None = None,
        *,
        normalization: IdNormalizationResult | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.errors = errors or [{"code": code, "path": "", "message": message}]
        self.normalization = normalization


@dataclass(frozen=True)
class DiagramValidation:
    value: dict[str, Any]
    plantuml_source: str
    normalization: IdNormalizationResult | None = None


def _schema_errors(error: ValidationError, prefix: str) -> list[dict[str, Any]]:
    results = []
    for item in error.errors(include_url=False, include_input=False):
        path = ".".join(str(part) for part in item["loc"])
        results.append(
            {
                "code": "schema.validation",
                "path": f"{prefix}.{path}" if path else prefix,
                "message": item["msg"],
            }
        )
    return results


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


def _forbidden_paths(value: Any, path: str = "") -> list[str]:
    found: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = f"{path}.{key}" if path else str(key)
            if key in FORBIDDEN_KEYS:
                found.append(child_path)
            found.extend(_forbidden_paths(child, child_path))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(_forbidden_paths(child, f"{path}.{index}" if path else str(index)))
    return found


def parse_diagram(
    text: str,
    diagram_type: DiagramType,
    *,
    plantuml_jar: Path | None = None,
    normalize_ids: bool = False,
) -> DiagramValidation:
    value = strict_json_object(text)
    forbidden = _forbidden_paths(value)
    if forbidden:
        raise OutputRejected(
            "output.forbidden_field",
            f"non-IR fields are forbidden: {', '.join(forbidden)}",
            [
                {"code": "output.forbidden_field", "path": path, "message": "field is outside semantic IR"}
                for path in forbidden
            ],
        )
    normalization = None
    if normalize_ids:
        try:
            normalization = normalize_generated_ids(diagram_type, value)
        except IdNormalizationError as error:
            raise OutputRejected(
                "id_normalization.ambiguous",
                str(error),
                [{"code": "id_normalization.ambiguous", "path": error.path, "message": str(error)}],
            ) from error
        value = normalization.diagram
    model_type = UseCaseDiagram if diagram_type == "usecase" else ClassDiagram
    lint_fn = lint_usecase if diagram_type == "usecase" else lint_class
    try:
        model = model_type.model_validate(value)
    except ValidationError as error:
        raise OutputRejected(
            "schema.validation",
            "diagram failed schema validation",
            _schema_errors(error, diagram_type),
            normalization=normalization,
        ) from error
    canonical = model.model_dump(mode="json", by_alias=True, exclude_none=True)
    errors = lint_fn(canonical)
    if errors:
        raise OutputRejected("lint.failed", "diagram failed UML lint", errors, normalization=normalization)
    source = plantuml.render(
        diagram_type,
        canonical,
        title="Generated UML sample",
        subtitle=None,
        show_ids=True,
        legend=True,
    )
    if not source.startswith("@startuml") or not source.rstrip().endswith("@enduml"):
        raise OutputRejected(
            "plantuml.invalid",
            "PlantUML renderer returned an invalid document",
            normalization=normalization,
        )
    if plantuml_jar is not None:
        if not plantuml_jar.is_file():
            raise RuntimeError(f"PlantUML jar does not exist: {plantuml_jar}")
        try:
            rendered = subprocess.run(
                ["java", "-jar", str(plantuml_jar), "--svg", "--pipe"],
                input=source,
                text=True,
                encoding="utf-8",
                capture_output=True,
                check=False,
                timeout=90,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise RuntimeError("PlantUML execution failed") from error
        if rendered.returncode != 0 or "<svg" not in rendered.stdout or "Syntax Error" in rendered.stdout:
            raise OutputRejected(
                "plantuml.render_failed",
                "PlantUML could not render the diagram",
                normalization=normalization,
            )
    return DiagramValidation(canonical, source, normalization)


def validate_sample(sample: dict[str, Any]) -> dict[str, Any]:
    try:
        model = Sample.model_validate(sample)
    except ValidationError as error:
        raise OutputRejected("sample.schema", "sample failed schema validation", _schema_errors(error, "sample")) from error
    canonical = model.model_dump(mode="json", by_alias=True, exclude_none=True)
    errors = lint(canonical)
    if errors:
        raise OutputRejected("sample.lint", "sample failed full lint", errors)
    return canonical


def word_count(text: str) -> int:
    return len(re.findall(r"\b[\w'-]+\b", text, flags=re.UNICODE))


def validate_requirements(text: str, minimum: int, maximum: int) -> str:
    if not isinstance(text, str) or text != text.strip() or not text:
        raise OutputRejected("requirements.format", "requirements must be nonblank text without outer whitespace")
    if "```" in text or text.startswith("{"):
        raise OutputRejected("requirements.format", "requirements must be plain text, not JSON or a code fence")
    count = word_count(text)
    if not minimum <= count <= maximum:
        raise OutputRejected(
            "requirements.word_count",
            f"requirements contain {count} words; expected {minimum}-{maximum}",
        )
    return text


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.casefold())


def _shingles(text: str, width: int = 5) -> set[tuple[str, ...]]:
    tokens = _tokens(text)
    if len(tokens) < width:
        return {tuple(tokens)} if tokens else set()
    return {tuple(tokens[index : index + width]) for index in range(len(tokens) - width + 1)}


def jaccard(left: str, right: str) -> float:
    a, b = _shingles(left), _shingles(right)
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b) if a or b else 0.0


def assert_no_golden_similarity(
    requirements: str,
    golden_requirements: dict[str, str],
    *,
    threshold: float = 0.8,
) -> tuple[str | None, float]:
    scores = [(sample_id, jaccard(requirements, text)) for sample_id, text in golden_requirements.items()]
    sample_id, score = max(scores, key=lambda item: item[1])
    if score > threshold:
        raise OutputRejected(
            "leakage.golden_similarity",
            f"requirements overlap {sample_id} at {score:.3f}, above {threshold:.3f}",
        )
    return sample_id, score
