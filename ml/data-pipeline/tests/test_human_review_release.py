from __future__ import annotations

import asyncio
import csv
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from uml_schema.prompts import build_class_messages, build_usecase_messages

from pipeline.dedup import DedupRunner, load_dedup_config
from pipeline.human_review import build_review_packet, load_review_decisions, sampled_ids
from pipeline.release import assign_splits, build_release, verify_release

ROOT = Path(__file__).resolve().parents[3]
PACKAGE = ROOT / "ml" / "data-pipeline"
GOLDEN = ROOT / "ml" / "schema" / "samples"
SAMPLE_IDS = ("sample_001", "sample_003", "sample_007")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


class _FakeEmbeddings:
    """Makes sample_001/sample_003 semantically close without lexical overlap."""

    def __init__(self, requirements: dict[str, str]) -> None:
        self.vectors = {
            requirements["sample_001"]: [1.0, 0.0, 0.0],
            requirements["sample_003"]: [1.0, 0.01, 0.0],
            requirements["sample_007"]: [0.0, 1.0, 0.0],
        }

    async def health(self, model_id: str) -> dict[str, Any]:
        return {"modelId": model_id, "ok": True, "statusCode": 200, "detail": "fake", "latencyMs": 0}

    async def embed(self, model_id: str, texts: list[str], *, batch_size: int) -> tuple[list[list[float]], list[dict[str, Any]]]:
        return [self.vectors[text] for text in texts], [{"modelId": model_id, "status": "success", "inputCount": len(texts)}]

    async def close(self) -> None:
        return None


def _chain(tmp_path: Path, rejected: frozenset[str] = frozenset()) -> dict[str, Path]:
    dataset = tmp_path / "dataset"
    rows = []
    requirements = {}
    for sample_id in SAMPLE_IDS:
        target = dataset / "accepted" / f"{sample_id}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((GOLDEN / f"{sample_id}.json").read_bytes())
        requirements[sample_id] = json.loads(target.read_text(encoding="utf-8"))["requirements"]
        rows.append({"sampleId": sample_id, "path": f"accepted/{sample_id}.json", "sha256": _sha(target), "producer": "test"})
    _json(dataset / "manifest.json", {"reviewedDatasetVersion": "test-v1", "lineage": "test fixture", "count": 3, "samples": rows})
    scores = {
        "requirementsCoverage": 5,
        "semanticCorrectness": 5,
        "umlQuality": 5,
        "internalConsistency": 5,
        "datasetUsefulness": 5,
    }
    decisions = [
        {
            "sampleId": row["sampleId"],
            "sampleSha256": row["sha256"],
            "riskRequiredStrong": row["sampleId"] == "sample_007",
            "decision": "rejected" if row["sampleId"] in rejected else "accepted",
            "reason": "test",
            "selectedVerdict": {
                "role": "strong",
                "modelId": "judge-test",
                "modelVersion": "test",
                "responseSha256": "0" * 64,
                "assessment": {"sampleId": row["sampleId"], "scores": scores, "criticalIssues": [], "warnings": []},
            },
        }
        for row in rows
    ]
    adjudication = dataset / "adjudication.json"
    _json(
        adjudication,
        {
            "adjudicationVersion": "1.0.0",
            "sourceManifestSha256": _sha(dataset / "manifest.json"),
            "evidenceManifestSha256": {},
            "decisions": decisions,
            "unresolvedSampleIds": [],
            "finalAdjudication": {"accepted": 3 - len(rejected), "rejected": len(rejected), "unresolved": 0},
        },
    )
    dedup = tmp_path / "dedup"
    config = load_dedup_config(PACKAGE / "config" / "dedup.yaml")
    asyncio.run(DedupRunner(config, client=_FakeEmbeddings(requirements)).run(dataset, adjudication, dedup))
    return {"dataset": dataset, "adjudication": adjudication, "dedup": dedup, "review": tmp_path / "review"}


def _fill(path: Path, decisions: dict[str, str], key: str = "sampleId", notes: str = "") -> None:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = list(reader.fieldnames or [])
        rows = list(reader)
    for row in rows:
        identity = row[key] if key == "sampleId" else f"{row['left']}/{row['right']}"
        if identity in decisions:
            row.update({"decision": decisions[identity], "reviewer": "human-test", "reviewedAt": "2026-09-26", "notes": notes})
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _packet(paths: dict[str, Path]) -> dict[str, Any]:
    return build_review_packet(paths["dataset"], paths["adjudication"], paths["dedup"], paths["review"], seed="test", fraction=0.34)


def _release(paths: dict[str, Path], out: Path) -> dict[str, Any]:
    return build_release(
        paths["dataset"],
        paths["adjudication"],
        paths["dedup"],
        paths["review"],
        out,
        version="test-v1",
        validation_fraction=0.34,
        seed="split",
        review_kind="human",
    )


def test_seeded_sample_reproduces_the_audited_ten_percent_selection() -> None:
    ids = [f"sample_{number}" for number in range(100, 150)]
    assert sampled_ids(ids, "AI-W2.4-human-review-v1", 0.10) == [
        "sample_117",
        "sample_132",
        "sample_141",
        "sample_102",
        "sample_144",
    ]


def test_packet_queues_risk_random_and_similarity_samples(tmp_path: Path) -> None:
    paths = _chain(tmp_path)
    packet = _packet(paths)
    reasons = {row["sampleId"]: row["reasons"] for row in packet["requiredSamples"]}
    assert "risk.high" in reasons["sample_007"]
    assert "dedup.queue" in reasons["sample_001"] and "dedup.queue" in reasons["sample_003"]
    assert [(row["left"], row["right"]) for row in packet["pairs"]] == [("sample_001", "sample_003")]
    assert len(packet["randomSampleIds"]) == 2
    with pytest.raises(ValueError, match="refusing to overwrite"):
        _packet(paths)


def test_release_is_human_gated_grouped_and_byte_identical(tmp_path: Path) -> None:
    paths = _chain(tmp_path)
    packet = _packet(paths)
    with pytest.raises(ValueError, match="decision must be one of"):
        _release(paths, tmp_path / "blocked")
    assert not (tmp_path / "blocked").exists()

    _fill(paths["review"] / "sample_decisions.csv", {row["sampleId"]: "accept" for row in packet["requiredSamples"]})
    _fill(paths["review"] / "pair_decisions.csv", {"sample_001/sample_003": "keep_both"}, key="pair")
    manifest = _release(paths, tmp_path / "v1")
    assert manifest["counts"]["includedSamples"] == 3
    assert manifest["counts"]["validationSamples"] == 1
    assert manifest["review"]["kind"] == "human"
    samples = [json.loads(line) for line in (tmp_path / "v1" / "samples.jsonl").read_text(encoding="utf-8").splitlines()]
    split = {row["sample"]["id"]: row["split"] for row in samples}
    assert split["sample_001"] == split["sample_003"]
    assert split["sample_007"] == "validation"

    train = [json.loads(line) for line in (tmp_path / "v1" / "train.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(train) == 4
    first = next(row["sample"] for row in samples if row["sample"]["id"] == "sample_001")
    usecase, class_record = train[0]["messages"], train[1]["messages"]
    assert usecase[:2] == build_usecase_messages(first["requirements"])
    assert class_record[:2] == build_class_messages(first["requirements"], first["usecase"])
    assert json.loads(usecase[2]["content"]) == first["usecase"]
    assert [message["role"] for message in usecase] == ["system", "user", "assistant"]

    assert verify_release(tmp_path / "v1")["datasetVersion"] == "test-v1"
    with pytest.raises(ValueError, match="immutable"):
        _release(paths, tmp_path / "v1")
    with (tmp_path / "v1" / "train.jsonl").open("a", encoding="utf-8") as handle:
        handle.write("\n")
    with pytest.raises(ValueError, match="hash drift"):
        verify_release(tmp_path / "v1")


def test_human_fix_and_pair_drop_exclude_samples(tmp_path: Path) -> None:
    paths = _chain(tmp_path)
    packet = _packet(paths)
    decisions = {row["sampleId"]: "accept" for row in packet["requiredSamples"]}
    decisions["sample_007"] = "fix"
    _fill(paths["review"] / "sample_decisions.csv", decisions)
    _fill(paths["review"] / "pair_decisions.csv", {"sample_001/sample_003": "drop_left"}, key="pair")
    with pytest.raises(ValueError, match="notes are required"):
        load_review_decisions(paths["review"])
    _fill(paths["review"] / "sample_decisions.csv", {"sample_007": "fix"}, notes="class.relations[0] direction")
    manifest = _release(paths, tmp_path / "v1")
    excluded = {row["sampleId"]: row["reason"] for row in manifest["excluded"]}
    assert excluded == {"sample_001": "review dropped in favour of sample_003", "sample_007": "review fix"}
    assert manifest["counts"]["includedSamples"] == 1


def test_review_is_bound_to_the_adjudication_it_saw(tmp_path: Path) -> None:
    paths = _chain(tmp_path)
    _packet(paths)
    adjudication = json.loads(paths["adjudication"].read_text(encoding="utf-8"))
    adjudication["adjudicationVersion"] = "tampered"
    _json(paths["adjudication"], adjudication)
    with pytest.raises(ValueError, match="dedup was not produced from this adjudication"):
        _release(paths, tmp_path / "v1")


def test_judge_rejected_samples_are_removed_but_unresolved_blocks(tmp_path: Path) -> None:
    paths = _chain(tmp_path / "rejected", frozenset({"sample_007"}))
    dedup = json.loads((paths["dedup"] / "manifest.json").read_text(encoding="utf-8"))
    assert dedup["sourceCount"] == 2
    packet = _packet(paths)
    assert {"sampleId": "sample_007", "reason": "adjudication rejected"} in packet["excluded"]
    assert "sample_007" not in {row["sampleId"] for row in packet["requiredSamples"]}

    blocked = _chain(tmp_path / "blocked-base")
    adjudication = json.loads(blocked["adjudication"].read_text(encoding="utf-8"))
    adjudication["unresolvedSampleIds"] = ["sample_007"]
    adjudication["finalAdjudication"] = {"accepted": 2, "rejected": 0, "unresolved": 1}
    adjudication["decisions"] = [row for row in adjudication["decisions"] if row["sampleId"] != "sample_007"]
    _json(blocked["adjudication"], adjudication)
    config = load_dedup_config(PACKAGE / "config" / "dedup.yaml")
    with pytest.raises(ValueError, match="zero unresolved"):
        asyncio.run(DedupRunner(config).run(blocked["dataset"], blocked["adjudication"], tmp_path / "blocked-dedup"))


def test_recorded_ai_review_is_hash_bound_complete_and_labelled(tmp_path: Path) -> None:
    from pipeline.human_review import apply_review_record

    paths = _chain(tmp_path)
    packet = _packet(paths)
    rows = [
        {"type": "sample", "sampleId": row["sampleId"], "sampleSha256": row["sampleSha256"], "decision": "accept",
         "reviewer": "independent-ai-review", "reviewedAt": "2026-09-27", "notes": ""}
        for row in packet["requiredSamples"]
    ] + [{"type": "pair", "left": "sample_001", "right": "sample_003", "decision": "keep_both",
          "reviewer": "independent-ai-review", "reviewedAt": "2026-09-27", "notes": "different sizes"}]
    record = tmp_path / "record.jsonl"

    def write(values: list[dict[str, Any]]) -> None:
        record.write_text("".join(json.dumps(value) + "\n" for value in values), encoding="utf-8")

    write([dict(rows[0], sampleSha256="0" * 64), *rows[1:]])
    with pytest.raises(ValueError, match="different content"):
        apply_review_record(paths["review"], record)
    write(rows[1:])
    with pytest.raises(ValueError, match="incomplete"):
        apply_review_record(paths["review"], record)
    write(rows)
    assert apply_review_record(paths["review"], record) == {"samples": len(packet["requiredSamples"]), "pairs": 1}
    with pytest.raises(ValueError, match="overwrite"):
        apply_review_record(paths["review"], record)
    manifest = build_release(
        paths["dataset"], paths["adjudication"], paths["dedup"], paths["review"], tmp_path / "v1",
        version="test-v1", validation_fraction=0.34, seed="split", review_kind="ai-delegated",
    )
    assert manifest["review"]["kind"] == "ai-delegated"
    assert "Review (ai-delegated)" in (tmp_path / "v1" / "README.md").read_text(encoding="utf-8")


def test_grouped_split_is_deterministic_and_keeps_links_together() -> None:
    ids = [f"sample_{number}" for number in range(100, 120)]
    first = assign_splits(ids, [("sample_100", "sample_101")], validation_fraction=0.2, seed="s")
    assert first == assign_splits(ids, [("sample_100", "sample_101")], validation_fraction=0.2, seed="s")
    assert first["sample_100"] == first["sample_101"]
    assert sum(value == "validation" for value in first.values()) == 4
