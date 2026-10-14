"""GoldenUML (Calamo, Mecella, Snoeck; SoSyM 2026) as an out-of-distribution test set.

The dataset is GPL-3.0 licensed, so it is never copied into this repository: ``fetch`` clones the pinned commit into
a cache directory outside the repo, and only scores are stored. Used for evaluation only, never for training.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

from .class_view import ClassView, from_plantuml

REPO_URL = "https://github.com/IlKaiser/text2uml.git"
PINNED_COMMIT = "253b26dc704d523209a5cba79686f8f7fab57d63"


@dataclass(frozen=True)
class GoldenCase:
    name: str
    description: str
    gold: ClassView
    language: str


def fetch(cache_dir: Path) -> Path:
    """Clone (or reuse) the pinned GoldenUML commit under ``cache_dir``; returns the dataset directory."""

    repo = cache_dir / "text2uml"
    if not (repo / ".git").is_dir():
        cache_dir.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", "--quiet", REPO_URL, str(repo)], check=True)
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True)
    if head.stdout.strip() != PINNED_COMMIT:
        subprocess.run(["git", "-C", str(repo), "fetch", "--quiet", "origin", PINNED_COMMIT], check=False)
        subprocess.run(["git", "-C", str(repo), "checkout", "--quiet", PINNED_COMMIT], check=True)
    return repo / "dataset"


def _metadata(path: Path) -> dict[str, str]:
    values = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            key, sep, value = line.partition(":")
            if sep:
                values[key.strip().lower()] = value.strip()
    return values


def load_cases(dataset_dir: Path) -> list[GoldenCase]:
    """Every case folder with a description and a gold ``plantuml.txt`` (the file the authors' scorer uses)."""

    cases = []
    for folder in sorted(path for path in dataset_dir.iterdir() if path.is_dir()):
        description, gold = folder / "description.md", folder / "plantuml.txt"
        if not (description.is_file() and gold.is_file()):
            continue
        meta = _metadata(folder / "metadata.txt")
        cases.append(
            GoldenCase(
                name=folder.name,
                description=description.read_text(encoding="utf-8", errors="replace").strip(),
                gold=from_plantuml(gold.read_text(encoding="utf-8", errors="replace")),
                language=meta.get("language", "English"),
            )
        )
    return cases


__all__ = ["GoldenCase", "PINNED_COMMIT", "fetch", "load_cases"]
