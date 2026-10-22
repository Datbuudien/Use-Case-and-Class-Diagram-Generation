"""Judge one parsed answer: deterministic fixes, schema, canonical form, uml_schema lint, size limits.

Lint is uml_schema's own (lint_usecase / lint_class), the very rules the collaboration service applies before it
writes anything, so a diagram that passes here is not refused there for a lint reason. A schema failure is reported
by the same functions (`code: "schema"`, paths such as `usecase.actors[0].id`), so the errors a repair round receives
are always uml_schema lint output — the format the repair task was trained on (KI-046).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError
from uml_schema import lint_class, lint_usecase
from uml_schema.models import ClassDiagram, UseCaseDiagram

from app.domain.job import DiagramType
from app.pipeline import autofix

# Security rules: no diagram this size is a sensible answer, and the editor and the layout are not built for one.
MAX_CLASSES = 25
MAX_USE_CASES = 20
MAX_ACTORS_AND_USE_CASES = 30


# Lint codes a diagram may still be applied with once repair has given up, shown to the user as warnings: the
# diagram is drawable and exportable, the editor marks each problem with its fix hint, and none of them is a guess
# the model could get right by being asked again (an orphan use case needs the actor only the user knows). Must stay
# within what the collaboration service tolerates (its contract/tolerated-lint.json, checked by test_contracts).
MILD_LINT_CODES = frozenset({"orphan-usecase", "dup-relation", "naming", "multi-edge-label"})


class TooLarge(ValueError):
    pass


@dataclass
class Verdict:
    # The answer after the fixes, as JSON — what a repair round shows the model.
    value: dict[str, Any]
    # The canonical diagram, when it passed the schema.
    canonical: dict[str, Any] | None
    errors: list[dict[str, Any]]
    fixes: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.canonical is not None and not self.errors

    @property
    def mild(self) -> bool:
        """Valid against the schema, and every lint error left is one the diagram may be applied with."""

        return self.canonical is not None and all(e.get("code") in MILD_LINT_CODES for e in self.errors)

    def fingerprint(self) -> str:
        """The answer as judged, independent of key order: equal fingerprints mean the same diagram."""

        return json.dumps(self.canonical if self.canonical is not None else self.value, sort_keys=True)


def _canonical(diagram_type: DiagramType, value: dict[str, Any]) -> dict[str, Any]:
    model = UseCaseDiagram if diagram_type == "usecase" else ClassDiagram
    return model.model_validate(value).model_dump(mode="json", by_alias=True, exclude_none=True)


def unchanged(diagram_type: DiagramType, answer: dict[str, Any], current: dict[str, Any]) -> bool:
    """The answer is the diagram the user already has (canonical form, key order ignored). A current diagram the
    schema refuses cannot equal a canonical answer."""

    try:
        return _canonical(diagram_type, current) == answer
    except ValidationError:
        return False


def _size_guard(diagram_type: DiagramType, diagram: dict[str, Any]) -> None:
    if diagram_type == "class":
        if len(diagram["classes"]) > MAX_CLASSES:
            raise TooLarge(f"the class diagram has {len(diagram['classes'])} classes; at most {MAX_CLASSES}")
        return
    use_cases, actors = len(diagram["useCases"]), len(diagram["actors"])
    if use_cases > MAX_USE_CASES:
        raise TooLarge(f"the use case diagram has {use_cases} use cases; at most {MAX_USE_CASES}")
    if use_cases + actors > MAX_ACTORS_AND_USE_CASES:
        raise TooLarge(f"the use case diagram has {use_cases + actors} actors and use cases; at most 30")


def judge(
    diagram_type: DiagramType,
    value: dict[str, Any],
    *,
    autofix_enabled: bool,
    normalize_ids: bool = False,
    current: dict[str, Any] | None = None,
) -> Verdict:
    fixes: list[str] = []
    if autofix_enabled and normalize_ids:
        value, done = autofix.normalize_ids(diagram_type, value)
        fixes += done
    if autofix_enabled and current is not None:
        value, done = autofix.cascade_deletes(diagram_type, current, value)
        fixes += done
    lint = lint_usecase if diagram_type == "usecase" else lint_class
    try:
        canonical = _canonical(diagram_type, value)
    except ValidationError:
        return Verdict(value, None, [dict(e) for e in lint(value)], fixes)
    if autofix_enabled and diagram_type == "class":
        fixed, done = autofix.enum_dependencies(canonical)
        if done:
            fixes += done
            canonical = _canonical(diagram_type, fixed)
            value = canonical
    _size_guard(diagram_type, canonical)
    errors = [dict(e) for e in lint(canonical)]
    return Verdict(value, canonical, errors, fixes)
