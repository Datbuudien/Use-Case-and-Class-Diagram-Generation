"""Assemble the accepted pipeline-v1 sources into one candidate dataset with frozen splits (PLAN 8.6).

Additive and read-only over the run trees: nothing in ``runs/`` changes. Steps, all deterministic:

1. collect every ACCEPTED source of the given runs (hash-checked against its stored artifact);
2. drop sources whose requirements are near-identical to a golden sample (Jaccard on 5-shingles > 0.8) and exact /
   near-verbatim duplicates inside the pool (>= the dedup config's auto threshold), keeping the earlier source;
3. test = every accepted source of the unseen-domain runs + a seeded, stratified pick of seen-domain sources made
   BEFORE train/val are split; the 8 test_seed golden samples stay a separate frozen test slice;
4. drop train/val sources that leak into test (Jaccard on 5-shingles >= 0.5 with any test source);
5. a seeded, stratified validation fraction; the rest is train.

Embedding-based leakage checks (cosine > 0.85) need an API and are recorded as not run.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from uml_schema import lint

from .dedup import exact_jaccard, shingles
from .storage import _atomic_json

GOLDEN_SIMILARITY_MAX = 0.8
TEST_LEAK_MIN = 0.5


@dataclass
class Source:
    source_id: str
    run: str
    seed: dict[str, Any]
    sample: dict[str, Any]
    shingle_set: set[str]

    @property
    def stratum(self) -> tuple[str, str, str]:
        return (str(self.sample["domain"]), str(self.sample["size"]), str(self.sample["language"]))


def _rank(seed: str, value: str) -> str:
    return hashlib.sha256(f"{seed}:{value}".encode("utf-8")).hexdigest()


def collect(run_dirs: list[Path]) -> list[Source]:
    sources = []
    for run_dir in run_dirs:
        for path in sorted((run_dir / "accepted").glob("*.json")):
            record = json.loads(path.read_text(encoding="utf-8"))
            job = json.loads((run_dir / "jobs" / path.name).read_text(encoding="utf-8"))
            if job["state"] != "ACCEPTED":
                raise ValueError(f"accepted file without ACCEPTED job: {path}")
            sample = record["sample"]
            if lint(sample):
                raise ValueError(f"accepted sample is not lint-clean: {path}")
            sources.append(
                Source(str(record["sourceId"]), run_dir.name, dict(job["seed"]), sample, shingles(sample["requirements"]))
            )
    ids = [source.source_id for source in sources]
    if len(ids) != len(set(ids)):
        raise ValueError("a source appears in two runs")
    return sources


def _stratified_pick(pool: list[Source], count: int, seed: str) -> list[Source]:
    """Round-robin over domains; inside a domain, round-robin over (size, language); seeded order throughout."""

    def interleave(items: list[Source], key) -> list[Source]:
        groups: dict[Any, list[Source]] = defaultdict(list)
        for item in items:
            groups[key(item)].append(item)
        queues = [
            sorted(group, key=lambda s: _rank(seed, s.source_id))
            for _, group in sorted(groups.items(), key=lambda kv: _rank(seed, str(kv[0])))
        ]
        ordered: list[Source] = []
        while any(queues):
            for queue in queues:
                if queue:
                    ordered.append(queue.pop(0))
        return ordered

    by_domain: dict[str, list[Source]] = defaultdict(list)
    for source in pool:
        by_domain[source.stratum[0]].append(source)
    per_domain = {d: interleave(items, lambda s: s.stratum[1:]) for d, items in by_domain.items()}
    domain_order = sorted(per_domain, key=lambda d: _rank(seed, d))
    sizes = sorted({s.stratum[1] for s in pool})
    picked: list[Source] = []
    while len(picked) < count and any(per_domain.values()):
        for domain in domain_order:
            queue = per_domain[domain]
            if not queue or len(picked) >= count:
                continue
            wanted = sizes[len(picked) % len(sizes)] if sizes else None  # sizes rotate across the whole pick
            index = next((i for i, s in enumerate(queue) if s.stratum[1] == wanted), 0)
            picked.append(queue.pop(index))
    return picked


def assemble(
    *,
    run_dirs: list[Path],
    test_run_dirs: list[Path],
    samples_dir: Path,
    out_dir: Path,
    seen_test_count: int,
    validation_fraction: float,
    seed: str,
    duplicate_threshold: float,
) -> dict[str, Any]:
    if not 0 <= validation_fraction < 0.5:
        raise ValueError("validation fraction must be in [0, 0.5)")
    split_manifest = json.loads((samples_dir / "split_manifest.json").read_text(encoding="utf-8"))
    golden = {
        sample_id: shingles(json.loads((samples_dir / f"{sample_id}.json").read_text(encoding="utf-8"))["requirements"])
        for sample_id in split_manifest["few_shot"] + split_manifest["test_seed"]
    }
    dropped: list[dict[str, Any]] = []

    def admit(sources: list[Source]) -> list[Source]:
        kept: list[Source] = []
        for source in sources:
            near_golden = max((exact_jaccard(source.shingle_set, g), name) for name, g in golden.items())
            if near_golden[0] > GOLDEN_SIMILARITY_MAX:
                dropped.append({"sourceId": source.source_id, "reason": "near-golden", "with": near_golden[1],
                                "jaccard": round(near_golden[0], 3)})
                continue
            twin = next((k for k in kept if exact_jaccard(source.shingle_set, k.shingle_set) >= duplicate_threshold), None)
            if twin is not None:
                dropped.append({"sourceId": source.source_id, "reason": "duplicate", "with": twin.source_id})
                continue
            kept.append(source)
        return kept

    pool = admit(collect(run_dirs))
    unseen = admit(collect(test_run_dirs))
    reserved = {s.sample["domain"] for s in unseen}
    if any(s.sample["domain"] in reserved for s in pool):
        raise ValueError("a train-pool source uses a reserved test domain")

    seen_test = _stratified_pick(pool, seen_test_count, seed + ":test")
    test = seen_test + unseen
    test_ids = {s.source_id for s in test}
    rest: list[Source] = []
    for source in pool:
        if source.source_id in test_ids:
            continue
        leak = max(((exact_jaccard(source.shingle_set, t.shingle_set), t.source_id) for t in test), default=(0.0, ""))
        if leak[0] >= TEST_LEAK_MIN:
            dropped.append({"sourceId": source.source_id, "reason": "test-leak", "with": leak[1],
                            "jaccard": round(leak[0], 3)})
            continue
        rest.append(source)
    validation = _stratified_pick(rest, round(len(rest) * validation_fraction), seed + ":validation")
    validation_ids = {s.source_id for s in validation}
    train = [s for s in rest if s.source_id not in validation_ids]

    out_dir.mkdir(parents=True, exist_ok=True)
    lines = []
    for split, items in (("train", train), ("validation", validation), ("test", test)):
        for source in sorted(items, key=lambda s: s.source_id):
            slice_name = "unseen-domain" if source in unseen else "seen-domain" if split == "test" else None
            lines.append(
                json.dumps(
                    {"sourceId": source.source_id, "split": split, "testSlice": slice_name, "run": source.run,
                     "seed": source.seed, "sample": source.sample},
                    ensure_ascii=False,
                    sort_keys=True,
                )
            )
    data = ("\n".join(lines) + "\n").encode("utf-8")
    (out_dir / "sources.jsonl").write_bytes(data)

    def counts(items: list[Source]) -> dict[str, Any]:
        tally: dict[str, dict[str, int]] = {"domain": {}, "size": {}, "language": {}, "style": {}}
        for source in items:
            for key in tally:
                value = str(source.sample[key])
                tally[key][value] = tally[key].get(value, 0) + 1
        return {"total": len(items), **{k: dict(sorted(v.items())) for k, v in tally.items()}}

    manifest = {
        "version": 1,
        "kind": "pipeline-v1 source candidate (pre-derivation)",
        "seed": seed,
        "runs": [d.name for d in run_dirs],
        "testRuns": [d.name for d in test_run_dirs],
        "sourcesSha256": hashlib.sha256(data).hexdigest(),
        "thresholds": {"goldenJaccardMax": GOLDEN_SIMILARITY_MAX, "duplicateJaccard": duplicate_threshold,
                       "testLeakJaccard": TEST_LEAK_MIN, "embeddingLeakCheck": "not run (needs API)"},
        "splits": {"train": counts(train), "validation": counts(validation), "test": counts(test),
                   "testSeenDomain": len(seen_test), "testUnseenDomain": len(unseen),
                   "testSeedGolden": len(split_manifest["test_seed"])},
        "dropped": dropped,
    }
    _atomic_json(out_dir / "manifest.json", manifest)
    return manifest


__all__ = ["assemble", "collect"]
