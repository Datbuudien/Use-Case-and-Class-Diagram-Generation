"""Public PlantUML renderer contract and legacy-artifact parity."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from uml_schema import plantuml
from uml_schema.models import UseCaseDiagram

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples"
VISUALIZATIONS = ROOT / "visualizations"


@pytest.mark.parametrize(
    "path",
    sorted(SAMPLES.glob("sample_*.json")),
    ids=lambda path: path.stem,
)
@pytest.mark.parametrize("diagram_type", ["usecase", "class"])
def test_default_render_is_byte_identical_to_frozen_sources(path: Path, diagram_type: str):
    sample = json.loads(path.read_text(encoding="utf-8"))
    label = "Use Case Diagram" if diagram_type == "usecase" else "Class Diagram"
    actual = plantuml.render(
        diagram_type,
        sample[diagram_type],
        title=f"{sample['id']} - {label} - {sample['domain']}",
        subtitle=None,
    )
    expected = (VISUALIZATIONS / f"{sample['id']}_{diagram_type}.puml").read_text(
        encoding="utf-8"
    )
    assert actual == expected


def test_render_accepts_model_and_supports_presentation_switches():
    sample = json.loads((SAMPLES / "sample_001.json").read_text(encoding="utf-8"))
    model = UseCaseDiagram.model_validate(sample["usecase"])
    output = plantuml.render(
        "usecase",
        model,
        title="Library",
        subtitle='Review "clean"\nnow',
        show_ids=False,
        legend=False,
    )
    assert 'title Library\\n<size:11>Review \\"clean\\"\\nnow</size>' in output
    assert "legend bottom" not in output
    assert "[a1]" not in output
    assert "[r1]" not in output
    assert output.endswith("@enduml\n")


def test_render_rejects_unknown_diagram_type():
    with pytest.raises(ValueError, match="diagram_type"):
        plantuml.render("sequence", {}, title="Invalid", subtitle=None)


def test_render_rejects_non_mapping_ir():
    with pytest.raises(TypeError, match="mapping or Pydantic"):
        plantuml.render("class", [], title="Invalid", subtitle=None)
