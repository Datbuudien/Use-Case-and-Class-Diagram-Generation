from __future__ import annotations

import asyncio
import json
from pathlib import Path

from pipeline.dedup import (
    DedupRunner,
    choose_winner,
    cosine_similarity,
    load_adjudicated_candidates,
    load_dedup_config,
    minhash_signature,
    minhash_similarity,
    normalize_requirements,
    shingles,
)

ROOT = Path(__file__).resolve().parents[3]
PACKAGE = ROOT / "ml" / "data-pipeline"
REVIEWED = PACKAGE / "manual" / "reviewed-100-149"


def test_normalization_minhash_and_cosine_are_deterministic() -> None:
    assert normalize_requirements("  Café—ORDER #42!  ") == "caf order 42"
    values = shingles("alpha beta gamma delta epsilon zeta", 5)
    first = minhash_signature(values, 64)
    assert first == minhash_signature(values, 64)
    assert minhash_similarity(first, first) == 1.0
    assert cosine_similarity([1.0, 0.0], [1.0, 0.0]) == 1.0
    assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == 0.0


def test_higher_judge_score_wins_with_stable_id_tie_break() -> None:
    candidates, _, _ = load_adjudicated_candidates(REVIEWED, REVIEWED / "adjudication.json")
    first, second = candidates[:2]
    # The evidence-backed rank is stable; a full tie falls back to lower ID.
    tied = type(second)(
        sample_id=second.sample_id,
        sample_hash=second.sample_hash,
        requirements=second.requirements,
        requirements_hash=second.requirements_hash,
        domain=second.domain,
        size=second.size,
        style=second.style,
        scores=first.scores,
        warnings=first.warnings,
        judge_source=second.judge_source,
        judge_model=second.judge_model,
    )
    assert choose_winner([tied, first]).sample_id == first.sample_id


def test_offline_dedup_is_conservative_and_preserves_sources(tmp_path: Path) -> None:
    config = load_dedup_config(PACKAGE / "config" / "dedup.yaml")
    assert config.version == "1.2.0"
    assert config.autoDuplicateJaccardThreshold == 0.90
    before = json.loads((REVIEWED / "manifest.json").read_text(encoding="utf-8"))
    manifest = asyncio.run(
        DedupRunner(config).run(REVIEWED, REVIEWED / "adjudication.json", tmp_path / "dedup")
    )
    after = json.loads((REVIEWED / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["mode"] == "local-fallback"
    assert manifest["sourceCount"] == manifest["kept"] == 50
    assert manifest["removed"] == 0
    assert manifest["pairCount"] == 1225
    assert manifest["humanReviewCount"] == 0
    assert before == after


def test_real_reviewed_dedup_evidence_is_internally_consistent() -> None:
    root = REVIEWED / "dedup-v1"
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    selection = json.loads((root / "selection.json").read_text(encoding="utf-8"))
    pairs = [json.loads(line) for line in (root / "pairs.jsonl").read_text(encoding="utf-8").splitlines()]
    duplicates = [
        json.loads(line) for line in (root / "duplicates.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert manifest["sourceCount"] == 50
    assert manifest["embeddingModel"] == "gemini-embedding-2"
    assert manifest["embeddingCandidateCount"] == 22
    assert manifest["duplicateEdgeCount"] == manifest["removed"] == 0
    assert manifest["kept"] == 50
    assert manifest["pairCount"] == len(pairs) == 1225
    assert manifest["kept"] == len(selection["keptSampleIds"])
    assert manifest["removed"] == len(selection["removedSampleIds"]) == len(duplicates)
    assert set(selection["keptSampleIds"]).isdisjoint(selection["removedSampleIds"])
    assert len(selection["keptSampleIds"]) + len(selection["removedSampleIds"]) == 50
    assert all(row["duplicate"] == (row["reason"] is not None) for row in pairs)
    assert all(not row["duplicate"] or row["lexicalConfirmation"] for row in pairs)
    assert all(row["sameDomain"] for row in pairs if row["embeddingCandidate"])
