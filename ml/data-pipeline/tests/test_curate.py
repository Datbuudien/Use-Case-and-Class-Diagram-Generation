from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.curate import curate_test

SAMPLES = Path(__file__).resolve().parents[3] / "ml" / "schema" / "samples"


def _dataset(tmp_path: Path) -> Path:
    sample = json.loads((SAMPLES / "sample_001.json").read_text(encoding="utf-8"))
    rows = [{"sourceId": "s1", "split": "test", "sample": sample}, {"sourceId": "s2", "split": "train", "sample": dict(sample, id="sample_002")}]
    (tmp_path / "sources.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    (tmp_path / "manifest.json").write_text("{}", encoding="utf-8")
    return tmp_path


def _curation(tmp_path: Path, edits: list[dict]) -> Path:
    path = tmp_path / "c.json"
    path.write_text(json.dumps({"review": {"kind": "human"}, "edits": edits}), encoding="utf-8")
    return path


def test_curation_applies_checked_edits_and_marks_test_review(tmp_path: Path) -> None:
    data = _dataset(tmp_path)
    edits = [
        {"sampleId": "sample_001", "op": "multiplicity", "from": "Member", "to": "Loan", "end": "to", "old": "0..*", "new": "0..*", "why": "w"},
        {"sampleId": "sample_001", "op": "add-usecase", "actor": "Member", "name": "View Loans", "description": "See loans.", "why": "w"},
    ]
    review = curate_test(data, _curation(tmp_path, edits))
    rows = [json.loads(l) for l in (data / "sources.jsonl").read_text(encoding="utf-8").splitlines()]
    test_row = next(r for r in rows if r["split"] == "test")
    assert review["correctedSamples"] == ["sample_001"] and test_row["review"] == "human"
    assert any(u["name"] == "View Loans" for u in test_row["sample"]["usecase"]["useCases"])
    assert "review" not in next(r for r in rows if r["split"] == "train")


@pytest.mark.parametrize("edit", [
    {"sampleId": "sample_001", "op": "multiplicity", "from": "Member", "to": "Loan", "end": "to", "old": "1", "new": "0..1", "why": "w"},
    {"sampleId": "sample_002", "op": "add-usecase", "actor": "Member", "name": "X", "description": "x", "why": "w"},
])
def test_stale_or_out_of_split_edits_fail(tmp_path: Path, edit: dict) -> None:
    with pytest.raises(ValueError):
        curate_test(_dataset(tmp_path), _curation(tmp_path, [edit]))
