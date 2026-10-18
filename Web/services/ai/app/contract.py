"""The IR and prompt contract, taken from the installed uml_schema package and never re-implemented here.

PROMPT_VERSION is recorded on every job: training, evaluation and this service build prompts with the same code, and
the version says which one a job used.
"""

from __future__ import annotations

from uml_schema import PROMPT_VERSION, SCHEMA_VERSION

__all__ = ["PROMPT_VERSION", "SCHEMA_VERSION"]
