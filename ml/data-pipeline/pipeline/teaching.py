"""Approved samples shown to the worker as a level-of-detail example (hash-bound, never golden few-shot or test)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .validation import validate_sample


def load_teaching_examples(root: Path, samples_dir: Path) -> tuple[list[dict[str, Any]], str]:
    """Return the verified examples and the manifest hash that binds a run to them ("none" when absent)."""

    manifest_path = root / "manifest.json"
    if not manifest_path.is_file():
        return [], "none"
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes.decode("utf-8"))
    split = json.loads((samples_dir / "split_manifest.json").read_text(encoding="utf-8"))
    golden = set(split["few_shot"]) | set(split["test_seed"])
    examples = []
    for row in manifest["examples"]:
        path = root / "examples" / str(row["file"])
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise ValueError(f"teaching example hash drift: {row['file']}")
        sample = validate_sample(json.loads(data.decode("utf-8")))
        if sample["id"] in golden:
            raise ValueError(f"a golden sample cannot be a teaching example: {sample['id']}")
        examples.append(sample)
    return examples, hashlib.sha256(manifest_bytes).hexdigest()


__all__ = ["load_teaching_examples"]
