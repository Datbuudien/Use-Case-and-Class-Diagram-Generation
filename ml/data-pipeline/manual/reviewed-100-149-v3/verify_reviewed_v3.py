"""Read-only verification of candidate-v3 against its immutable candidate-v2 source."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(__file__).resolve().parents[4]
SOURCE = HERE.parent / "reviewed-100-149-v2"
sys.path[:0] = [str(ROOT / "ml/schema"), str(ROOT / "ml/data-pipeline")]

from pipeline.config import load_taxonomy  # noqa: E402
from pipeline.judging import load_candidates  # noqa: E402
from pipeline.validation import parse_diagram, validate_sample  # noqa: E402

DOMAINS = {"ecommerce", "banking", "healthcare", "education", "logistics", "iot"}


def require(value: bool, message: str) -> None:
    if not value:
        raise RuntimeError(message)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plantuml-jar", type=Path)
    args = parser.parse_args()
    sizes = {item.id: item for item in load_taxonomy(ROOT / "ml/data-pipeline/config/taxonomy.yaml").sizes}
    candidates, _ = load_candidates(HERE)
    sources, _ = load_candidates(SOURCE)
    source_by_id = {str(sample["id"]): (sample, digest) for sample, digest in sources}
    ledger = {json.loads(line)["sampleId"]: json.loads(line) for line in (HERE / "repair_ledger.jsonl").read_text(encoding="utf-8").splitlines()}
    require(len(candidates) == len(source_by_id) == len(ledger) == 50, "candidate/source/ledger count mismatch")
    rendered = changed = methods = constraints = 0
    for sample, digest in candidates:
        sample_id = str(sample["id"])
        source, source_digest = source_by_id[sample_id]
        row = ledger[sample_id]
        require(sample["requirements"] == source["requirements"], f"{sample_id}: requirements changed")
        require(row["sourceSha256"] == source_digest and row["targetSha256"] == digest, f"{sample_id}: lineage hash drift")
        require(row["changed"] == (digest != source_digest), f"{sample_id}: ledger changed flag is wrong")
        if not row["changed"]:
            require((HERE / "accepted" / f"{sample_id}.json").read_bytes() == (SOURCE / "accepted" / f"{sample_id}.json").read_bytes(), f"{sample_id}: unchanged file is not byte-identical")
        else:
            require(bool(row["changes"]), f"{sample_id}: repair has no recorded change")
        changed += int(row["changed"])
        require(
            row["requirementsSha256"] == hashlib.sha256(sample["requirements"].encode("utf-8")).hexdigest(),
            f"{sample_id}: requirements hash drift",
        )
        require(sample["domain"] in DOMAINS, f"{sample_id}: domain not a taxonomy id")
        size = sizes[sample["size"]]
        require(size.minUseCases <= len(sample["usecase"]["useCases"]) <= size.maxUseCases, f"{sample_id}: use-case count outside {size.id}")
        require(size.minClasses <= len(sample["class"]["classes"]) <= size.maxClasses, f"{sample_id}: class count outside {size.id}")
        used = {endpoint for item in sample["usecase"]["relations"] for endpoint in (item["from"], item["to"])}
        unused = [item["id"] for item in [*sample["usecase"]["actors"], *sample["usecase"]["useCases"]] if item["id"] not in used]
        require(not unused, f"{sample_id}: unused actors/use cases {unused}")
        for kind in ("usecase", "class"):
            parsed = parse_diagram(
                json.dumps(sample[kind], ensure_ascii=False, separators=(",", ":")),
                kind,
                plantuml_jar=args.plantuml_jar,
                normalize_ids=False,
            )
            require(parsed.value == sample[kind], f"{sample_id}/{kind}: non-canonical diagram")
            rendered += int(args.plantuml_jar is not None)
        require(validate_sample(sample) == sample, f"{sample_id}: full sample validation failed")
        methods += sum(len(item["methods"]) for item in sample["class"]["classes"])
        constraints += len(sample["usecase"]["constraints"]) + len(sample["class"]["constraints"])
    print(f"samples=50 changed={changed} diagrams=100 rendered={rendered} methods={methods} constraints={constraints} PASS")


if __name__ == "__main__":
    main()
