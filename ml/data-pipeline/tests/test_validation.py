from __future__ import annotations

import json
from pathlib import Path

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
