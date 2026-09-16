#!/usr/bin/env python3
"""Backward-compatible runner for the current pytest suite.

Run ``python test_lint.py`` from this directory if an older workflow still uses
that command. Pytest collection itself is intentionally side-effect free.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Sequence


def main(extra_args: Sequence[str] | None = None) -> int:
    try:
        import pytest
    except ImportError:
        print(
            'pytest is required; install the "dev" extra from ml/schema first.',
            file=sys.stderr,
        )
        return 2

    test_file = Path(__file__).with_name("test_samples.py")
    args = [str(test_file), "-q", "-p", "no:cacheprovider"]
    args.extend(extra_args or ())
    return int(pytest.main(args))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
