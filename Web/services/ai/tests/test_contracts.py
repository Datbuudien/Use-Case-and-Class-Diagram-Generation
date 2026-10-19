"""Contracts this service shares with others, checked against the other side's own files:
- the collaboration service's apply fixtures (Web/services/collab/contract/*.example.json, which its own tests run
  against the real server);
- the output gate of the dataset pipeline (ml/data-pipeline/pipeline/validation.py), mirrored in app.pipeline."""

from __future__ import annotations

import importlib.util
import json
import sys
from types import ModuleType
from typing import Any

import pytest

from app.clients.collab import ApplyRequest, ApplyResponse, ExportedDiagram
from app.pipeline import output_gate
from app.pipeline.validate import MILD_LINT_CODES
from tests.model_fakes import COLLAB_CONTRACT, REPO_ROOT, as_answer, class_ir, usecase_ir


def _example(name: str) -> dict[str, Any]:
    return json.loads((COLLAB_CONTRACT / f"{name}.example.json").read_text(encoding="utf-8"))


def test_apply_request_example_round_trips_exactly():
    example = _example("apply.request")
    assert ApplyRequest.model_validate(example).body() == example


def test_apply_request_omits_absent_optional_fields():
    """The collaboration service's schema has optional fields that may not be null."""

    request = ApplyRequest.model_validate(
        {
            "jobId": "6f1b0a7e-6d8e-4a2a-9e9e-4c3b2a1d0e5f",
            "userId": "1c73fd4a-13b7-433c-b964-3fdf03ee0973",
            "diagrams": [{"type": "class", "ir": class_ir(), "mode": "replace"}],
        }
    )
    assert set(request.body()["diagrams"][0]) == {"type", "ir", "mode"}


def test_apply_response_example_is_understood_and_change_set_kept_verbatim():
    example = _example("apply.response")
    response = ApplyResponse.model_validate(example)
    assert str(response.snapshot_id) == example["snapshotId"]
    assert response.change_set == example["changeSet"]
    assert [d.diagram_id for d in response.diagrams] == [d["diagramId"] for d in example["diagrams"]]


def test_apply_response_highlight_is_read():
    example = _example("apply.response")
    response = ApplyResponse.model_validate(example)
    for diagram, raw in zip(response.diagrams, example["diagrams"], strict=True):
        assert diagram.highlight.node_keys == raw["highlight"]["nodeKeys"]
        assert diagram.highlight.edge_keys == raw["highlight"]["edgeKeys"]


def test_mild_lint_codes_are_ones_the_collaboration_service_tolerates():
    """A code the AI service accepts as a warning but collab does not would turn every such job into a 422."""

    published = json.loads((COLLAB_CONTRACT / "tolerated-lint.json").read_text(encoding="utf-8"))["codes"]
    assert MILD_LINT_CODES <= set(published)


def test_ir_export_shape_from_the_handoff():
    # docs/handoff/W5-WEB.md, GET /internal/docs/{projectId}/ir
    exported = ExportedDiagram.model_validate(
        {"diagramId": "RmVjTlWZDyYq", "diagramType": "usecase", "ir": usecase_ir(), "idToKey": {"a1": "pws_xwf9Sohk"}}
    )
    assert exported.diagram_type == "usecase"
    assert exported.id_to_key == {"a1": "pws_xwf9Sohk"}


# --- output gate parity -------------------------------------------------------------------------------------------


def _dataset_gate() -> ModuleType:
    path = REPO_ROOT / "ml" / "data-pipeline" / "pipeline" / "validation.py"
    if not path.is_file():
        pytest.skip(f"dataset pipeline not in this checkout: {path}")
    spec = importlib.util.spec_from_file_location("dataset_validation", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    except ImportError as error:
        pytest.skip(f"dataset pipeline gate cannot be imported here: {error}")
    return module


_UC = as_answer(usecase_ir())
GATE_INPUTS = [
    _UC,
    as_answer(class_ir()),
    "",
    " " + _UC,
    _UC + "\n",
    f"```json\n{_UC}\n```",
    f"Here you go: {_UC}",
    _UC[:-5],
    _UC[:-1] + ",}",
    "[" + _UC + "]",
    '"just a string"',
    "{}",
    "{ }",
    '{"a": 1} {"b": 2}',
    json.dumps({"summary": "added", "diagram": usecase_ir()}),
    json.dumps({**usecase_ir(), "changes": []}),
    json.dumps({"actions": [{"op": "add"}]}),
    json.dumps({"patch": [{"op": "replace", "path": "/system/name"}]}),
    json.dumps({**class_ir(), "layout": {"c1": {"x": 1, "y": 2}}}),
    json.dumps({"classes": [{"id": "c1", "x": 10, "y": 20, "w": 100, "h": 50}]}),
    json.dumps({"nested": {"deeper": [{"changeLog": ["x"]}]}}),
    '{"schemaVersion": "1.2", "name": NaN}',
]


@pytest.mark.parametrize("text", GATE_INPUTS)
def test_output_gate_matches_the_dataset_gate(text: str):
    dataset = _dataset_gate()

    def run(strict, forbidden) -> tuple[str, Any]:
        try:
            value = strict(text)
        except ValueError as error:
            return "rejected", getattr(error, "code", type(error).__name__)
        return "accepted", (value, forbidden(value))

    ours = run(output_gate.strict_json_object, output_gate.forbidden_paths)
    theirs = run(dataset.strict_json_object, dataset._forbidden_paths)
    assert ours == theirs
    assert output_gate.FORBIDDEN_KEYS == dataset.FORBIDDEN_KEYS


def test_accept_rejects_oversized_answers_before_parsing():
    with pytest.raises(output_gate.OutputRejected) as caught:
        output_gate.accept("{" + " " * 300 + "}", max_bytes=100)
    assert caught.value.code == "output.too_large"
