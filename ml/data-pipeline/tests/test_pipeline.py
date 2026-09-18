from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from pathlib import Path

from pipeline.config import load_registry, load_taxonomy
from pipeline.fewshot import FewShotRepository
from pipeline.generator import PipelineRunner
from pipeline.provider import FakeProvider
from pipeline.router import ModelRegistry, ModelRouter
from pipeline.storage import PipelineStore

ROOT = Path(__file__).resolve().parents[3]
PACKAGE = ROOT / "ml" / "data-pipeline"
SCHEMA = ROOT / "ml" / "schema"


async def _no_sleep(_: float) -> None:
    return None


class _SizeMismatchProvider(FakeProvider):
    async def generate(self, model_id, request):
        response = await super().generate(model_id, request)
        if request.task != "class":
            return response
        value = json.loads(response.text)
        while len(value["classes"]) < 8:
            index = len(value["classes"]) + 1
            value["classes"].append(
                {
                    "id": f"c{index}",
                    "name": f"ExtraEntity{index}",
                    "kind": "class",
                    "isAbstract": False,
                    "attributes": [],
                    "methods": [],
                }
            )
        return replace(response, text=json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def _runner(output: Path, provider=None) -> PipelineRunner:
    registry_config = load_registry(PACKAGE / "config" / "models.yaml")
    registry = ModelRegistry(registry_config)
    router = ModelRouter(registry, {registry_config.provider: provider or FakeProvider()}, sleep=_no_sleep)
    return PipelineRunner(
        taxonomy=load_taxonomy(PACKAGE / "config" / "taxonomy.yaml"),
        router=router,
        few_shots=FewShotRepository(SCHEMA / "samples"),
        store=PipelineStore(output),
        contract_dir=SCHEMA / "contract",
    )


def test_fake_pipeline_is_valid_auditable_and_resume_safe(tmp_path: Path) -> None:
    runner = _runner(tmp_path)
    first = asyncio.run(runner.run(3))
    assert first.as_dict() == {
        "requested": 3,
        "accepted": 3,
        "rejected": 0,
        "skipped": 0,
        "deferred": 0,
        "blocker": None,
    }
    samples = [json.loads(line) for line in (tmp_path / "samples.jsonl").read_text(encoding="utf-8").splitlines()]
    attempts = [json.loads(line) for line in (tmp_path / "attempts.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [record["sample"]["id"] for record in samples] == ["sample_100", "sample_101", "sample_102"]
    assert all(record["sample"]["language"] == "en" for record in samples)
    assert all(record["provenance"]["usecase"]["fewShot"] == "sample_001" for record in samples)
    assert not {"sample_002", "sample_004", "sample_005", "sample_006", "sample_008", "sample_009", "sample_010", "sample_011"} & {
        record["provenance"]["usecase"]["fewShot"] for record in samples
    }
    assert len(attempts) == 9
    assert all("promptHash" in attempt and "outputHash" in attempt for attempt in attempts)
    manifest = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["accepted"] == 3
    assert manifest["rejected"] == 0
    assert manifest["attempts"] == 9
    assert manifest["promptVersion"] == "1.0.0"

    second = asyncio.run(runner.run(3))
    assert second.skipped == 3
    assert second.accepted == 0
    assert len((tmp_path / "samples.jsonl").read_text(encoding="utf-8").splitlines()) == 3
    assert len((tmp_path / "attempts.jsonl").read_text(encoding="utf-8").splitlines()) == 9


def test_full_sample_size_mismatch_enters_class_repair(tmp_path: Path) -> None:
    runner = _runner(tmp_path, _SizeMismatchProvider())
    stats = asyncio.run(runner.run(1))
    assert stats.accepted == 1
    assert stats.rejected == 0
    record = json.loads((tmp_path / "samples.jsonl").read_text(encoding="utf-8"))
    assert len(record["sample"]["class"]["classes"]) <= 7
    assert record["provenance"]["class"]["repaired"] == "true"
    attempts = [json.loads(line) for line in (tmp_path / "attempts.jsonl").read_text(encoding="utf-8").splitlines()]
    assert attempts[-1]["task"] == "repair_class_sample_1"
