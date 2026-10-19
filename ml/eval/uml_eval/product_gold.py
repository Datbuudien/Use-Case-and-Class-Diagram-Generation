"""Gold for product jobs: the requirement texts and edit instructions of the golden samples and of a dataset release.

A product job is matched to gold only through what the export carries:
- a generate job by its `promptHash` — SHA-256 of the prompt as the model received it, cleaned the way the AI service
  cleans it — against the same hash of every gold requirements text; failing that, by the masked prompt and the gold
  text after whitespace and case folding (only possible when nothing in the prompt was masked);
- an edit job by its instruction text against the instructions of the release's edit records. The diagram the product
  edited is the user's, not the record's current diagram, so an edit match tells what was asked (the record's op), never
  what the right answer is.

Gold generation scores reuse ``metrics.score_ir`` on the diagrams the job wrote (`finalIr`).
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .baselines import SCHEMA_ROOT
from .metrics import score_ir

DEFAULT_RELEASE = Path(__file__).resolve().parents[2] / "data-pipeline" / "datasets" / "uml-v1.1.0"
GOLDEN_DIR = SCHEMA_ROOT / "samples"
RELEASE_SPLITS = ("test", "validation", "train")

_REQUIREMENTS = re.compile(r"<requirements>\n?(.*?)\n?</requirements>", re.DOTALL)
_INSTRUCTION = re.compile(r"<instruction>\n?(.*?)\n?</instruction>", re.DOTALL)

# The element-level F1 each targeted diagram is judged by; below the floor a valid diagram is a semantic failure.
CORE_METRIC = {"usecase": "useCases", "class": "classes"}
SEMANTIC_F1_FLOOR = 0.5
SCORE_KEYS = {
    "usecase": ("actors", "useCases", "useCaseRelationsTyped"),
    "class": ("classes", "enums", "attributes", "methods", "classRelationsTyped"),
}


def clean_prompt(text: str) -> str:
    """The AI service's prompt cleaning (services/ai app.domain.prompt_text.clean) without its length check: CRLF to LF,
    control characters other than line breaks and tabs dropped, outer whitespace trimmed. `promptHash` is taken after
    it, so gold texts are hashed after it too."""

    text = text.replace("\r\n", "\n")
    return "".join(ch for ch in text if ch in "\n\t" or unicodedata.category(ch) != "Cc").strip()


def prompt_sha256(text: str) -> str:
    return hashlib.sha256(clean_prompt(text).encode("utf-8")).hexdigest()


def fold_text(text: str) -> str:
    return " ".join(text.split()).casefold()


@dataclass(frozen=True)
class GoldDiagrams:
    """One requirements text with its gold diagrams (either may be missing in a release that lacks the record)."""

    source: str  # "golden" (ml/schema/samples) or "release"
    id: str
    split: str
    diagrams: dict[str, dict[str, Any]]


@dataclass(frozen=True)
class GoldEdit:
    record_id: str
    source_id: str
    split: str
    op: str
    family: str | None
    diagram: str | None


@dataclass
class GoldIndex:
    by_hash: dict[str, list[GoldDiagrams]] = field(default_factory=dict)
    by_text: dict[str, list[GoldDiagrams]] = field(default_factory=dict)
    edits: dict[str, list[GoldEdit]] = field(default_factory=dict)
    # What the index was built from, with content hashes: part of an import's identity.
    sources: dict[str, Any] = field(default_factory=dict)

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(json.dumps(self.sources, sort_keys=True).encode("utf-8")).hexdigest()

    def add_diagrams(self, requirements: str, gold: GoldDiagrams) -> None:
        self.by_hash.setdefault(prompt_sha256(requirements), []).append(gold)
        self.by_text.setdefault(fold_text(requirements), []).append(gold)

    def match_generate(self, prompt: str, prompt_hash: str, masked_any: bool) -> tuple[str, list[GoldDiagrams]]:
        """("hash" | "text" | "none", matches) — golden samples first, then the release in split order."""

        if prompt_hash in self.by_hash:
            return "hash", self.by_hash[prompt_hash]
        if not masked_any and fold_text(prompt) in self.by_text:
            return "text", self.by_text[fold_text(prompt)]
        return "none", []

    def match_edit(self, instruction: str) -> list[GoldEdit]:
        return self.edits.get(fold_text(instruction), [])


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_gold(golden_dir: Path = GOLDEN_DIR, release: Path | None = DEFAULT_RELEASE) -> GoldIndex:
    index = GoldIndex()
    split_of: dict[str, str] = {}
    manifest = golden_dir / "split_manifest.json"
    if manifest.is_file():
        for split, ids in json.loads(manifest.read_text(encoding="utf-8")).items():
            if isinstance(ids, list):
                split_of.update({sample_id: split for sample_id in ids})
    golden_files = sorted(golden_dir.glob("sample_*.json"))
    for path in golden_files:
        sample = json.loads(path.read_text(encoding="utf-8"))
        sample_id = str(sample["id"])
        gold = GoldDiagrams(
            "golden", sample_id, split_of.get(sample_id, "unknown"),
            {kind: sample[kind] for kind in ("usecase", "class") if isinstance(sample.get(kind), dict)},
        )
        index.add_diagrams(str(sample["requirements"]), gold)
    index.sources["golden"] = {"samples": {path.name: _sha256_file(path) for path in golden_files}}
    if release is not None:
        _load_release(index, release)
    return index


def _load_release(index: GoldIndex, release: Path) -> None:
    records: dict[tuple[str, int], dict[str, Any]] = {}
    for line in (release / "records.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            record = json.loads(line)
            records[(record["split"], int(record["line"]))] = record
    texts: dict[str, str] = {}
    diagrams: dict[str, dict[str, dict[str, Any]]] = {}
    splits: dict[str, str] = {}
    for split in RELEASE_SPLITS:
        path = release / f"{split}.jsonl"
        if not path.is_file():
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            record = records.get((split, number))
            if record is None or record["task"] not in ("usecase", "class", "edit"):
                continue
            messages = json.loads(line)["messages"]
            user = next(m["content"] for m in messages if m["role"] == "user")
            if record["task"] == "edit":
                instruction = _block(_INSTRUCTION, user)
                if instruction is not None:
                    index.edits.setdefault(fold_text(instruction), []).append(
                        GoldEdit(record["recordId"], record["sourceId"], split, record["op"], record.get("family"),
                                 record.get("diagram"))
                    )
                continue
            requirements = _block(_REQUIREMENTS, user)
            if requirements is None:
                continue
            source = record["sourceId"]
            texts.setdefault(source, requirements)
            splits.setdefault(source, split)
            diagrams.setdefault(source, {})[record["task"]] = json.loads(messages[-1]["content"])
    for source in sorted(texts):
        index.add_diagrams(texts[source], GoldDiagrams("release", source, splits[source], diagrams[source]))
    meta = json.loads((release / "manifest.json").read_text(encoding="utf-8"))
    index.sources["release"] = {
        "datasetVersion": meta.get("datasetVersion", release.name),
        "manifestSha256": _sha256_file(release / "manifest.json"),
        "recordsSha256": _sha256_file(release / "records.jsonl"),
    }


def _block(pattern: re.Pattern[str], text: str) -> str | None:
    match = pattern.search(text)
    return html.unescape(match.group(1)) if match else None


def score_generation(final_ir: list[dict[str, Any]], gold: GoldDiagrams) -> dict[str, dict[str, float]]:
    """Per diagram the job wrote and the gold has: rounded F1 of the SCORE_KEYS metrics."""

    written = {item["type"]: item["ir"] for item in final_ir if isinstance(item, dict) and isinstance(item.get("ir"), dict)}
    kinds = [kind for kind in ("usecase", "class") if kind in written and kind in gold.diagrams]
    if not kinds:
        return {}
    empty = {"usecase": {"actors": [], "useCases": [], "relations": [], "constraints": []},
             "class": {"classes": [], "relations": [], "constraints": []}}
    scored = score_ir(
        {kind: written.get(kind, empty[kind]) for kind in ("usecase", "class")},
        {kind: gold.diagrams.get(kind, empty[kind]) for kind in ("usecase", "class")},
    )
    return {kind: {key: round(float(scored[key]["f1"]), 4) for key in SCORE_KEYS[kind]} for kind in kinds}


def below_floor(scores: dict[str, dict[str, float]]) -> list[str]:
    """Diagram kinds whose core F1 is under SEMANTIC_F1_FLOOR."""

    return [kind for kind, values in scores.items() if values[CORE_METRIC[kind]] < SEMANTIC_F1_FLOOR]
