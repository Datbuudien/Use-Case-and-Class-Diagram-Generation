from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.assemble import assemble

ROOT = Path(__file__).resolve().parents[3]
SAMPLES = ROOT / "ml" / "schema" / "samples"


def _run(tmp: Path, name: str, samples: list[dict], domain: str | None = None) -> Path:
    run = tmp / name
    (run / "accepted").mkdir(parents=True)
    (run / "jobs").mkdir()
    for index, sample in enumerate(samples):
        sample = dict(sample, id=f"sample_{300 + index:03d}")
        if domain:
            sample["domain"] = domain
        source = f"source_{name}_{index:03d}"
        (run / "accepted" / f"{source}.json").write_text(json.dumps({"sourceId": source, "sample": sample}), encoding="utf-8")
        (run / "jobs" / f"{source}.json").write_text(json.dumps({"state": "ACCEPTED", "seed": {"i": index}}), encoding="utf-8")
    return run


def _variant(base: dict, index: int) -> dict:
    words = " ".join(f"rule{index}x{n} applies to record{index}y{n}." for n in range(60))
    return dict(base, requirements=f"Distinct scenario {index}. {words}")


def test_splits_are_disjoint_balanced_and_drop_duplicates_and_golden_copies(tmp_path: Path) -> None:
    base = json.loads((SAMPLES / "sample_001.json").read_text(encoding="utf-8"))
    pool = [_variant(base, i) for i in range(20)]
    pool.append(dict(pool[3]))  # exact duplicate
    pool.append(dict(base))  # copy of a golden sample
    runs = [_run(tmp_path, "pool", pool)]
    unseen = [_run(tmp_path, "unseen", [_variant(base, 100 + i) for i in range(3)], domain="manufacturing")]
    manifest = assemble(run_dirs=runs, test_run_dirs=unseen, samples_dir=SAMPLES, out_dir=tmp_path / "out",
                        seen_test_count=4, validation_fraction=0.25, seed="t", duplicate_threshold=0.9)
    reasons = sorted(d["reason"] for d in manifest["dropped"])
    assert reasons == ["duplicate", "near-golden"]
    rows = [json.loads(line) for line in (tmp_path / "out" / "sources.jsonl").read_text(encoding="utf-8").splitlines()]
    by_split = {split: {r["sourceId"] for r in rows if r["split"] == split} for split in ("train", "validation", "test")}
    assert not (by_split["train"] & by_split["test"]) and not (by_split["validation"] & by_split["test"])
    assert len(by_split["test"]) == 4 + 3 and manifest["splits"]["testUnseenDomain"] == 3
    assert {r["testSlice"] for r in rows if r["split"] == "test"} == {"seen-domain", "unseen-domain"}
    again = assemble(run_dirs=runs, test_run_dirs=unseen, samples_dir=SAMPLES, out_dir=tmp_path / "again",
                     seen_test_count=4, validation_fraction=0.25, seed="t", duplicate_threshold=0.9)
    assert again["sourcesSha256"] == manifest["sourcesSha256"]  # deterministic


def test_reserved_domain_in_train_pool_is_refused(tmp_path: Path) -> None:
    base = json.loads((SAMPLES / "sample_001.json").read_text(encoding="utf-8"))
    runs = [_run(tmp_path, "pool", [_variant(base, 0)], domain="manufacturing")]
    unseen = [_run(tmp_path, "unseen", [_variant(base, 1)], domain="manufacturing")]
    with pytest.raises(ValueError, match="reserved test domain"):
        assemble(run_dirs=runs, test_run_dirs=unseen, samples_dir=SAMPLES, out_dir=tmp_path / "out",
                 seen_test_count=0, validation_fraction=0.1, seed="t", duplicate_threshold=0.9)
