#!/usr/bin/env python3
"""Backward-compatible entry point for the current sample generator.

The canonical implementation moved to ``generate.py``. Keeping this wrapper
means old commands and imports remain safe: they can no longer regenerate the
frozen dataset from the retired schema-v1.1 definitions.
"""

from __future__ import annotations

import sys

from generate import main
from uml_schema import lint
from samples_src import samples

__all__ = ["lint", "main", "samples"]


if __name__ == "__main__":
    sys.exit(main())
