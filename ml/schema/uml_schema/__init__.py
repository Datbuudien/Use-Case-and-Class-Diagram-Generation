"""Public API for the executable UML IR and model-interaction contract."""

from . import models, plantuml, prompts
from .id_normalization import (
    ID_NORMALIZER_VERSION,
    IdChange,
    IdNormalizationError,
    IdNormalizationResult,
    normalize_generated_ids,
)
from .lint import lint, lint_class, lint_usecase
from .models import SCHEMA_VERSION
from .prompts import (
    PROMPT_VERSION,
    build_class_messages,
    build_edit_messages,
    build_repair_messages,
    build_usecase_messages,
)

__all__ = [
    "PROMPT_VERSION",
    "ID_NORMALIZER_VERSION",
    "SCHEMA_VERSION",
    "build_class_messages",
    "build_edit_messages",
    "build_repair_messages",
    "build_usecase_messages",
    "lint",
    "lint_class",
    "lint_usecase",
    "models",
    "IdChange",
    "IdNormalizationError",
    "IdNormalizationResult",
    "normalize_generated_ids",
    "plantuml",
    "prompts",
]
