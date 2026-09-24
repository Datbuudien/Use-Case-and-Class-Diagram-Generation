from __future__ import annotations

import subprocess
import sys
from pathlib import Path


PACKAGE = Path(__file__).resolve().parents[1]
REPO_ROOT = PACKAGE.parents[1]
VERIFIER = PACKAGE / "manual" / "reviewed-100-149" / "verify_reviewed.py"


def test_reviewed_candidate_manifest_and_samples_are_current() -> None:
    result = subprocess.run(
        [sys.executable, "-B", str(VERIFIER)],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    assert "samples=50 diagrams=100" in result.stdout
    assert "PASS" in result.stdout
