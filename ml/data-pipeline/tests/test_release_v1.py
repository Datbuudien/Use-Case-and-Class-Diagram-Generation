from __future__ import annotations

import json
from pathlib import Path

import pytest
from uml_schema.prompts import build_edit_messages, build_usecase_messages

from pipeline.derive_plan import build_derived
from pipeline.derive_review import required_names
from pipeline.release_v1 import build_release_v1

SAMPLES = Path(__file__).resolve().parents[3] / "ml" / "schema" / "samples"


def _rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _write_rows(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def _dataset(tmp_path: Path) -> Path:
    split = json.loads((SAMPLES / "split_manifest.json").read_text(encoding="utf-8"))
    rows = [{"sourceId": f"src_{i}", "split": ("train", "validation")[i % 2],
             "sample": json.loads((SAMPLES / f"{sample_id}.json").read_text(encoding="utf-8"))}
            for i, sample_id in enumerate(split["few_shot"][:4])]
    data = tmp_path / "data"
    data.mkdir()
    _write_rows(data / "sources.jsonl", rows)
    (data / "manifest.json").write_text(json.dumps({"sourcesSha256": "x", "splits": {"train": {"total": 2}}}),
                                        encoding="utf-8")
    build_derived(data, SAMPLES, seed="t", edits_test=2, edits_trainval=4, repairs_test=2, repairs_trainval=4)
    edits = _rows(data / "derived" / "edits.jsonl")
    for i, edit in enumerate(edits):
        edit["instruction"] = "Change " + ", ".join(required_names(edit)) + "."
        edit["review"] = {"judge": "claude", "ok": i != 0, "problem": None if i else "drift"}
    _write_rows(data / "derived" / "edits.jsonl", edits)
    repairs = _rows(data / "derived" / "repairs.jsonl")
    for repair in repairs:
        if repair["mode"] == "semantic":
            repair["review"] = {"judge": "claude", "ok": False, "problem": "x"}
    _write_rows(data / "derived" / "repairs.jsonl", repairs)
    return data


def test_release_keeps_splits_drops_flagged_and_uses_exact_prompts(tmp_path: Path) -> None:
    data = _dataset(tmp_path)
    manifest = build_release_v1(data, SAMPLES, tmp_path / "rel", version="t")
    records = _rows(tmp_path / "rel" / "records.jsonl")
    edits = _rows(data / "derived" / "edits.jsonl")
    repairs = _rows(data / "derived" / "repairs.jsonl")
    semantic = sum(r["mode"] == "semantic" for r in repairs)
    assert manifest["excludedDerived"] == {"edit:review": 1, **({"repair:review": semantic} if semantic else {})}
    assert manifest["totals"]["edit"] == len(edits) - 1
    assert manifest["totals"]["repair"] == len(repairs) - semantic
    assert manifest["counts"]["test"]["usecase"] == 8  # golden test_seed samples join the test split
    for split in ("train", "validation", "test"):
        lines = _rows(tmp_path / "rel" / f"{split}.jsonl")
        assert len(lines) == sum(r["split"] == split for r in records)
        assert all([m["role"] for m in line["messages"]] == ["system", "user", "assistant"] for line in lines)
    first_uc = next(r for r in records if r["task"] == "usecase" and r["split"] == "train")
    line = _rows(tmp_path / "rel" / "train.jsonl")[first_uc["line"] - 1]
    source = next(r for r in _rows(data / "sources.jsonl") if r["sourceId"] == first_uc["sourceId"])
    assert line["messages"][:2] == build_usecase_messages(source["sample"]["requirements"])
    kept = next(e for e in edits if e["review"]["ok"])
    record = next(r for r in records if r.get("recordId") == kept["recordId"])
    line = _rows(tmp_path / "rel" / f"{record['split']}.jsonl")[record["line"] - 1]
    assert line["messages"][:2] == build_edit_messages(kept["requirements"], kept["current"], kept["instruction"])
    assert json.loads(line["messages"][2]["content"]) == kept["target"]
    with pytest.raises(FileExistsError):
        build_release_v1(data, SAMPLES, tmp_path / "rel", version="t")
