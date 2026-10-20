"""Frozen prompt/rubric assets for pipeline-v1 agent attempts."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


ASSET_FILENAMES = (
    "rubric-v1.md",
    "verdict.schema.json",
    "judge-prompt.md",
    "focus-codex.txt",
    "focus-claude.txt",
    "worker-generate-batch.md",
    "worker-fix-batch.md",
    "worker-edit-instruction-batch.md",
    "worker-result.schema.json",
    "light-edit-instruction.md",
    "light-semantic-repair.md",
    "light-paraphrase.md",
    "golden-conventions.json",
    "confirm-prompt.md",
    "confirmation.schema.json",
    "worker-lessons.md",
)


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def stable_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


@dataclass(frozen=True)
class AgentAssets:
    root: Path
    version: str
    aggregate_sha256: str
    files: dict[str, str]

    def text(self, name: str) -> str:
        if name not in self.files:
            raise KeyError(f"asset is not frozen in manifest: {name}")
        return (self.root / name).read_text(encoding="utf-8")

    @property
    def verdict_schema(self) -> dict[str, Any]:
        return self.json_schema("verdict.schema.json")

    def json_schema(self, name: str) -> dict[str, Any]:
        value = json.loads(self.text(name))
        if not isinstance(value, dict):
            raise ValueError(f"{name} must be an object")
        return value

    @property
    def convention_ids(self) -> frozenset[str]:
        value = json.loads(self.text("golden-conventions.json"))
        return frozenset(str(row["id"]) for row in value["conventions"])


def calculate_manifest(root: Path, *, version: str = "agent-assets-v1.13") -> dict[str, Any]:
    files = {}
    for name in ASSET_FILENAMES:
        path = root / name
        if not path.is_file():
            raise ValueError(f"missing agent asset: {name}")
        files[name] = sha256_bytes(path.read_bytes())
    aggregate = sha256_bytes(stable_json({"version": version, "files": files}).encode("utf-8"))
    return {"version": version, "aggregateSha256": aggregate, "files": files}


def load_assets(root: Path) -> AgentAssets:
    manifest_path = root / "manifest.json"
    if not manifest_path.is_file():
        raise ValueError("agent asset manifest is missing")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or set(manifest) != {"version", "aggregateSha256", "files"}:
        raise ValueError("agent asset manifest has an unexpected shape")
    version = manifest["version"]
    if not isinstance(version, str) or not version:
        raise ValueError("agent asset version is invalid")
    expected = calculate_manifest(root, version=version)
    if manifest != expected:
        raise ValueError("agent asset hash drift")
    return AgentAssets(
        root=root.resolve(),
        version=version,
        aggregate_sha256=str(manifest["aggregateSha256"]),
        files=dict(manifest["files"]),
    )


__all__ = ["ASSET_FILENAMES", "AgentAssets", "calculate_manifest", "load_assets", "sha256_bytes", "stable_json"]
