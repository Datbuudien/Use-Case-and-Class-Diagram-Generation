from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.curate import curate_sources
from pipeline.derive import make_edit
from pipeline.multiplicity_sweep import fix_problem, propagate_to_derived

SAMPLES = Path(__file__).resolve().parents[3] / "ml" / "schema" / "samples"


def _sample() -> dict:
    return json.loads((SAMPLES / "sample_003.json").read_text(encoding="utf-8"))


def _fix(**over: str) -> dict:
    sample = _sample()
    quote = sample["requirements"].split(".")[0]
    return {"from": "Order", "to": "Restaurant", "end": "to", "old": "1", "new": "0..1", "quote": quote,
            "why": "test", **over}


def test_fix_checks_relation_value_relaxation_and_verbatim_quote() -> None:
    sample = _sample()
    assert fix_problem(sample, _fix()) is None
    assert "found 0" in fix_problem(sample, _fix(to="Nowhere"))
    assert "not '1..*'" in fix_problem(sample, _fix(old="1..*", new="0..*"))
    assert "allowed" in fix_problem(sample, _fix(new="0..*"))
    assert "verbatim" in fix_problem(sample, _fix(quote="an invented sentence about invoices"))


def _dataset(tmp_path: Path, split: str = "train") -> Path:
    sample = _sample()
    data = tmp_path / "data"
    (data / "derived").mkdir(parents=True)
    (data / "sources.jsonl").write_text(json.dumps({"sourceId": "s1", "split": split, "sample": sample}) + "\n",
                                        encoding="utf-8")
    (data / "manifest.json").write_text("{}", encoding="utf-8")
    edit = make_edit(sample["class"], "class", "update", "member", "t")
    assert edit is not None
    touching = make_edit(sample["class"], "class", "update", "relation", "t")
    rows = [{"recordId": "e1", "sourceId": "s1", "diagram": "class", "current": edit.before, "target": edit.after}]
    if touching is not None:
        rows.append({"recordId": "e2", "sourceId": "s1", "diagram": "class", "current": touching.before,
                     "target": touching.after})
    (data / "derived" / "edits.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    (data / "derived" / "repairs.jsonl").write_text("", encoding="utf-8")
    return data


def _curation(tmp_path: Path, splits: list[str]) -> Path:
    fix = {k: v for k, v in _fix().items() if k != "quote"}
    path = tmp_path / "c.json"
    path.write_text(json.dumps({"splits": splits, "review": {"kind": "ai", "judge": "claude"},
                                "edits": [{"sampleId": "sample_003", "op": "multiplicity", **fix}]}), encoding="utf-8")
    return path


def test_curation_reaches_sources_and_untouched_derived_records(tmp_path: Path) -> None:
    data = _dataset(tmp_path)
    curation = _curation(tmp_path, ["train", "validation"])
    entry = curate_sources(data, curation)
    assert entry["correctedSamples"] == ["sample_003"]
    source = json.loads((data / "sources.jsonl").read_text(encoding="utf-8"))
    names = {c["id"]: c["name"] for c in source["sample"]["class"]["classes"]}
    relation = next(r for r in source["sample"]["class"]["relations"]
                    if (names[r["from"]], names[r["to"]]) == ("Order", "Restaurant"))
    assert relation["toMultiplicity"] == "0..1" and source["curation"] == ["test"]
    stats = propagate_to_derived(data, curation)
    rows = {r["recordId"]: r for r in map(json.loads, (data / "derived" / "edits.jsonl").read_text().splitlines())}
    assert stats["patched"] + stats["stale"] == len(rows)
    for row in rows.values():
        for side in ("current", "target"):
            ids = {c["id"]: c["name"] for c in row[side]["classes"]}
            for r in row[side]["relations"]:
                if (ids[r["from"]], ids[r["to"]]) == ("Order", "Restaurant") and "staleAfterCuration" not in row:
                    assert r["toMultiplicity"] == "0..1"


def test_sources_curation_refuses_test_split_and_other_splits(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="curate_test"):
        curate_sources(_dataset(tmp_path), _curation(tmp_path, ["test"]))
    with pytest.raises(ValueError, match="outside"):
        curate_sources(_dataset(tmp_path / "v", "validation"), _curation(tmp_path, ["train"]))
