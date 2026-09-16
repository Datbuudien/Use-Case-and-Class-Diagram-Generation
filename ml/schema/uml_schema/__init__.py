"""Public API for the executable UML IR schema contract."""

from . import models
from .lint import lint, lint_class, lint_usecase
from .models import SCHEMA_VERSION

__all__ = ["SCHEMA_VERSION", "lint", "lint_class", "lint_usecase", "models"]
