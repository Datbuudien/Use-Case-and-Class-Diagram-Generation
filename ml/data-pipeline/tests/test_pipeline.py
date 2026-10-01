from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from pathlib import Path

import pytest
from uml_schema import PROMPT_VERSION

from pipeline.config import load_registry, load_taxonomy
from pipeline.fewshot import FewShotRepository
from pipeline.generator import PipelineRunner
from pipeline.provider import FakeProvider
from pipeline.router import ModelRegistry, ModelRouter
from pipeline.storage import PipelineStore
from pipeline.types import GenerationRequest, ModelRole, ProviderError, RoutingUnavailable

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


class _WrongIdProvider(FakeProvider):
    async def generate(self, model_id, request):
        response = await super().generate(model_id, request)
        if request.task not in {"usecase", "class"}:
            return response
        value = json.loads(response.text)
        if request.task == "usecase":
            value["constraints"].append(
                {"id": "c1", "target": "uc1", "category": "precondition", "text": "The authorized user has access."}
            )
        else:
            value["relations"].append(
                {
                    "id": "rel1",
                    "type": "association",
                    "from": "c1",
                    "to": "c2",
                    "fromMultiplicity": "1",
                    "toMultiplicity": "0..*",
                    "label": "items",
                }
            )
        return replace(response, text=json.dumps(value, ensure_ascii=False, separators=(",", ":")))


class _RepairWrongIdProvider(FakeProvider):
    async def generate(self, model_id, request):
        response = await super().generate(model_id, request)
        if request.task == "requirements":
            return response
        value = json.loads(response.text)
        if request.task == "class":
            value["classes"][0]["id"] = "entity"
        elif request.task == "repair_class_1":
            value["relations"].append(
                {
                    "id": "rel_c1_c2",
                    "type": "association",
                    "from": "c1",
                    "to": "c2",
                    "fromMultiplicity": "1",
                    "toMultiplicity": "0..*",
                    "label": "items",
                }
            )
        return replace(response, text=json.dumps(value, ensure_ascii=False, separators=(",", ":")))


class _SizeRepairWrongIdProvider(_SizeMismatchProvider):
    async def generate(self, model_id, request):
        response = await super().generate(model_id, request)
        if request.task != "repair_class_sample_1":
            return response
        value = json.loads(response.text)
        value["relations"].append(
            {
                "id": "rel_c1_c2",
                "type": "association",
                "from": "c1",
                "to": "c2",
                "fromMultiplicity": "1",
                "toMultiplicity": "0..*",
                "label": "items",
            }
        )
        return replace(response, text=json.dumps(value, ensure_ascii=False, separators=(",", ":")))


class _TaskTrackingProvider(FakeProvider):
    def __init__(self, fail_class: bool = False) -> None:
        self.tasks: list[str] = []
        self.fail_class = fail_class

    async def generate(self, model_id, request):
        self.tasks.append(request.task)
        if self.fail_class and request.task == "class":
            raise ProviderError("stop provider", status_code=401)
        return await super().generate(model_id, request)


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
    assert manifest["promptVersion"] == PROMPT_VERSION
    assert manifest["generationRepairNormalizationVersion"] == "1.0.0"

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


def test_generated_id_prefixes_are_normalized_with_raw_lineage(tmp_path: Path) -> None:
    runner = _runner(tmp_path, _WrongIdProvider())
    stats = asyncio.run(runner.run(1))
    assert stats.accepted == 1
    assert stats.rejected == 0
    sample_record = json.loads((tmp_path / "samples.jsonl").read_text(encoding="utf-8"))
    assert sample_record["provenance"]["usecase"]["idNormalized"] == "true"
    assert sample_record["provenance"]["class"]["idNormalized"] == "true"
    assert sample_record["provenance"]["usecase"]["repaired"] == "false"
    normalizations = [json.loads(line) for line in (tmp_path / "normalizations.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(normalizations) == 2
    assert {row["task"] for row in normalizations} == {"usecase", "class"}
    assert all(row["rawOutput"] and row["normalizedDiagram"] and row["changes"] for row in normalizations)
    assert all(row["version"] == "1.1.0" for row in normalizations)
    assert json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))["normalizations"] == 2


def test_generation_repair_output_normalizes_ids_and_keeps_lineage(tmp_path: Path) -> None:
    runner = _runner(tmp_path, _RepairWrongIdProvider())
    stats = asyncio.run(runner.run(1))
    assert stats.accepted == 1
    record = json.loads((tmp_path / "samples.jsonl").read_text(encoding="utf-8"))
    provenance = record["provenance"]["class"]
    assert provenance["repaired"] == "true"
    assert provenance["idNormalized"] == "true"
    assert provenance["generationRepairNormalizationVersion"] == "1.0.0"
    assert record["sample"]["class"]["relations"][0]["id"] == "e1"
    rows = [json.loads(line) for line in (tmp_path / "normalizations.jsonl").read_text(encoding="utf-8").splitlines()]
    final = next(row for row in rows if row["normalizationId"] == provenance["normalizationId"])
    assert final["task"] == "class"
    assert final["changes"] == [{"after": "e1", "before": "rel_c1_c2", "path": "relations[0].id"}]


def test_sample_size_repair_replaces_stale_normalization_provenance(tmp_path: Path) -> None:
    runner = _runner(tmp_path, _SizeRepairWrongIdProvider())
    stats = asyncio.run(runner.run(1))
    assert stats.accepted == 1
    record = json.loads((tmp_path / "samples.jsonl").read_text(encoding="utf-8"))
    provenance = record["provenance"]["class"]
    assert provenance["repaired"] == "true"
    assert provenance["idNormalized"] == "true"
    assert record["sample"]["class"]["relations"][0]["id"] == "e1"
    rows = [json.loads(line) for line in (tmp_path / "normalizations.jsonl").read_text(encoding="utf-8").splitlines()]
    final = next(row for row in rows if row["normalizationId"] == provenance["normalizationId"])
    assert final["task"] == "class"


def test_stage_checkpoint_resumes_without_repeating_completed_calls(tmp_path: Path) -> None:
    first_provider = _TaskTrackingProvider(fail_class=True)
    first = asyncio.run(_runner(tmp_path, first_provider).run(1))
    assert first.deferred == 1
    assert first_provider.tasks == ["requirements", "usecase", "class"]
    stages = [json.loads(line)["stage"] for line in (tmp_path / "stages.jsonl").read_text(encoding="utf-8").splitlines()]
    assert stages == ["requirements", "usecase"]

    resumed_provider = _TaskTrackingProvider()
    resumed = asyncio.run(_runner(tmp_path, resumed_provider).run(1))
    assert resumed.accepted == 1
    assert resumed_provider.tasks == ["class"]


def test_requirements_bank_prepares_once_and_is_reused_for_ir(tmp_path: Path) -> None:
    provider = _TaskTrackingProvider()
    runner = _runner(tmp_path, provider)
    assert asyncio.run(runner.prepare_requirements(2)) == {"requested": 2, "prepared": 2, "reused": 0}
    assert provider.tasks == ["requirements", "requirements"]
    assert asyncio.run(runner.prepare_requirements(2)) == {"requested": 2, "prepared": 0, "reused": 2}
    assert provider.tasks == ["requirements", "requirements"]
    assert asyncio.run(runner.run(2)).accepted == 2
    assert provider.tasks == ["requirements", "requirements", "usecase", "class", "usecase", "class"]


def test_fixed_model_pilot_never_substitutes_gemma_ir(tmp_path: Path) -> None:
    runner = _runner(tmp_path)
    runner.fixed_structured_model = True

    async def unavailable(role, request, *, estimated_tokens):
        assert role == ModelRole.STRUCTURED_IR
        raise RoutingUnavailable("fixed Lite unavailable")

    runner._route = unavailable  # type: ignore[method-assign]
    request = GenerationRequest("job-a", None, "usecase", [{"role": "user", "content": "prompt"}])
    with pytest.raises(RoutingUnavailable, match="fixed Lite"):
        asyncio.run(runner._route_ir(request, estimated_tokens=10))
