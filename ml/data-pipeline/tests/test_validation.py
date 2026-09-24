from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from pipeline.fewshot import FewShotRepository
from pipeline.validation import (
    OutputRejected,
    assert_no_golden_similarity,
    parse_diagram,
    validate_requirements,
)

ROOT = Path(__file__).resolve().parents[3]
SAMPLES = ROOT / "ml" / "schema" / "samples"


def test_strict_output_rejects_prose_and_non_ir_fields() -> None:
    sample = json.loads((SAMPLES / "sample_001.json").read_text(encoding="utf-8"))
    raw = json.dumps(sample["usecase"], ensure_ascii=False, separators=(",", ":"))
    with pytest.raises(OutputRejected, match="exactly one JSON object"):
        parse_diagram("Here is the result: " + raw, "usecase")
    polluted = dict(sample["usecase"])
    polluted["summary"] = "created a diagram"
    with pytest.raises(OutputRejected) as caught:
        parse_diagram(json.dumps(polluted), "usecase")
    assert caught.value.code == "output.forbidden_field"


def test_canonical_diagrams_pass_schema_lint_and_plantuml() -> None:
    sample = json.loads((SAMPLES / "sample_011.json").read_text(encoding="utf-8"))
    for diagram_type in ("usecase", "class"):
        result = parse_diagram(
            json.dumps(sample[diagram_type], ensure_ascii=False, separators=(",", ":")),
            diagram_type,
        )
        assert result.plantuml_source.startswith("@startuml")
        assert result.plantuml_source.rstrip().endswith("@enduml")


def test_generation_only_id_normalization_runs_before_strict_schema_gate() -> None:
    sample = json.loads((SAMPLES / "sample_001.json").read_text(encoding="utf-8"))
    diagram = sample["class"]
    diagram["relations"][0]["id"] = "r1"
    raw = json.dumps(diagram, ensure_ascii=False, separators=(",", ":"))
    with pytest.raises(OutputRejected) as strict:
        parse_diagram(raw, "class")
    assert strict.value.code == "schema.validation"
    repaired = parse_diagram(raw, "class", normalize_ids=True)
    assert repaired.value["relations"][0]["id"] == "e1"
    assert [change.as_dict() for change in repaired.normalization.changes] == [
        {"path": "relations[0].id", "before": "r1", "after": "e1"}
    ]


def test_compound_generated_ids_pass_the_same_strict_gates_after_normalization() -> None:
    sample = json.loads((SAMPLES / "sample_001.json").read_text(encoding="utf-8"))
    diagram = sample["class"]
    diagram["relations"][0]["id"] = "rel_c3_c4"
    diagram["constraints"][0]["id"] = "con_c1_1"
    raw = json.dumps(diagram, ensure_ascii=False, separators=(",", ":"))
    with pytest.raises(OutputRejected) as strict:
        parse_diagram(raw, "class")
    assert strict.value.code == "schema.validation"
    repaired = parse_diagram(raw, "class", normalize_ids=True)
    assert repaired.value["relations"][0]["id"] == "e1"
    assert repaired.value["constraints"][0]["id"] == "k1"


def test_rejected_normalized_diagram_exposes_the_normalized_draft_for_repair() -> None:
    sample = json.loads((SAMPLES / "sample_001.json").read_text(encoding="utf-8"))
    diagram = sample["class"]
    diagram["relations"][0]["id"] = "rel_c3_c4"
    diagram["classes"][0]["id"] = "entity"
    raw = json.dumps(diagram, ensure_ascii=False, separators=(",", ":"))
    with pytest.raises(OutputRejected) as caught:
        parse_diagram(raw, "class", normalize_ids=True)
    assert caught.value.code == "schema.validation"
    assert caught.value.normalization is not None
    assert caught.value.normalization.diagram["relations"][0]["id"] == "e1"
    assert caught.value.normalization.diagram["classes"][0]["id"] == "entity"


def test_requirements_word_count_and_golden_similarity_fail_closed() -> None:
    repository = FewShotRepository(SAMPLES)
    exact = repository.golden_requirements["sample_002"]
    validate_requirements(exact, 120, 400)
    with pytest.raises(OutputRejected) as caught:
        assert_no_golden_similarity(exact, repository.golden_requirements)
    assert caught.value.code == "leakage.golden_similarity"
    with pytest.raises(OutputRejected) as short:
        validate_requirements("Too short.", 120, 400)
    assert short.value.code == "requirements.word_count"


def test_real_plantuml_gate_rejects_failed_svg_render(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sample = json.loads((SAMPLES / "sample_001.json").read_text(encoding="utf-8"))
    raw = json.dumps(sample["usecase"], ensure_ascii=False, separators=(",", ":"))
    jar = tmp_path / "plantuml.jar"
    jar.write_bytes(b"test")
    calls = []

    def render(command, **kwargs):
        calls.append((command, kwargs["input"]))
        return SimpleNamespace(returncode=0, stdout="<svg></svg>")

    monkeypatch.setattr("pipeline.validation.subprocess.run", render)
    parse_diagram(raw, "usecase", plantuml_jar=jar)
    assert calls[0][0] == ["java", "-jar", str(jar), "--svg", "--pipe"]
    assert calls[0][1].startswith("@startuml")

    def broken(_command, **_kwargs):
        return SimpleNamespace(returncode=1, stdout="Syntax Error")

    monkeypatch.setattr("pipeline.validation.subprocess.run", broken)
    with pytest.raises(OutputRejected) as caught:
        parse_diagram(raw, "usecase", plantuml_jar=jar)
    assert caught.value.code == "plantuml.render_failed"


def test_unicode_class_diagram_renders_with_local_plantuml_jar_when_available() -> None:
    jar = Path(os.environ.get("TEMP", "")) / "plantuml-1.2026.8.jar"
    if not jar.is_file():
        pytest.skip("local PlantUML jar unavailable")
    sample = json.loads((SAMPLES / "sample_001.json").read_text(encoding="utf-8"))
    raw = json.dumps(sample["class"], ensure_ascii=False, separators=(",", ":"))
    assert parse_diagram(raw, "class", plantuml_jar=jar).plantuml_source.startswith("@startuml")
