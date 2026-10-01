from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from uml_schema import PROMPT_VERSION
from uml_schema.models import ClassDiagram, UseCaseDiagram

from pipeline.config import load_registry, load_taxonomy
from pipeline.fewshot import EXPECTED_SELECTION, FewShotRepository

ROOT = Path(__file__).resolve().parents[3]
PACKAGE = ROOT / "ml" / "data-pipeline"
SAMPLES = ROOT / "ml" / "schema" / "samples"


def test_taxonomy_has_exact_v0_cross_product() -> None:
    taxonomy = load_taxonomy(PACKAGE / "config" / "taxonomy.yaml")
    assert taxonomy.language == "en"
    assert len(taxonomy.domains) == 12
    assert len(taxonomy.sizes) == 3
    assert len(taxonomy.styles) == 3
    assert len(taxonomy.domains) * len(taxonomy.sizes) * len(taxonomy.styles) == 108
    assert [(size.id, size.minClasses, size.maxClasses) for size in taxonomy.sizes] == [
        ("small", 4, 7),
        ("medium", 8, 14),
        ("large", 15, 25),
    ]


def test_registry_roles_weights_and_disabled_zero_quota() -> None:
    registry = load_registry(PACKAGE / "config" / "models.yaml")
    by_id = {model.id: model for model in registry.models}
    assert registry.reserveRatio == 0.9
    assert by_id["gemini-3.5-flash-lite"].weight == 70
    assert by_id["gemini-3.1-flash-lite"].weight == 30
    assert by_id["gemma-4-31b-it"].priority < by_id["gemma-4-26b-a4b-it"].priority
    assert all(
        model.enabled or model.disabledReason
        for model in registry.models
    )
    assert all(
        model.enabled or min(model.quota.rpm, model.quota.tpm, model.quota.rpd) == 0 or "404" in model.disabledReason
        for model in registry.models
    )


def test_registry_rejects_a_structured_role_without_capability() -> None:
    source = {
        "version": 1,
        "provider": "test",
        "requestTimeoutSeconds": 45,
        "failureCooldownSeconds": 300,
        "reserveRatio": 0.9,
        "resetTimezone": "UTC",
        "models": [
            {
                "id": "bad",
                "roles": ["requirements", "structured_ir", "repair"],
                "capabilities": ["text"],
                "priority": 1,
                "weight": 1,
                "quota": {"rpm": 1, "tpm": 1, "rpd": 1},
            }
        ],
    }
    from pipeline.config import RegistryConfig

    with pytest.raises(ValueError, match="structured_output"):
        RegistryConfig.model_validate(source)


def test_few_shot_selection_is_manifest_only_and_messages_are_schema_clean() -> None:
    repository = FewShotRepository(SAMPLES)
    assert {size: repository.select(size)["id"] for size in EXPECTED_SELECTION} == EXPECTED_SELECTION
    assert not set(EXPECTED_SELECTION.values()) & set(repository.manifest["test_seed"])
    usecase_messages, usecase_id = repository.messages(
        "usecase", size="small", requirements="A new unrelated requirements document."
    )
    usecase_target = json.loads(usecase_messages[2]["content"])
    UseCaseDiagram.model_validate(usecase_target)
    class_messages, class_id = repository.messages(
        "class",
        size="small",
        requirements="A new unrelated requirements document.",
        usecase_diagram=usecase_target,
    )
    ClassDiagram.model_validate(json.loads(class_messages[2]["content"]))
    assert usecase_id == class_id == "sample_001"
    assert usecase_messages[2]["role"] == class_messages[2]["role"] == "assistant"
    assert PROMPT_VERSION == "1.2.0"


def test_few_shot_repository_fails_closed_if_test_seed_is_selected(tmp_path: Path) -> None:
    copied = tmp_path / "samples"
    copied.mkdir()
    for path in SAMPLES.glob("sample_*.json"):
        shutil.copy2(path, copied / path.name)
    manifest = json.loads((SAMPLES / "split_manifest.json").read_text(encoding="utf-8"))
    manifest["few_shot"].remove("sample_001")
    manifest["test_seed"].append("sample_001")
    (copied / "split_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="absent|test_seed"):
        FewShotRepository(copied)
