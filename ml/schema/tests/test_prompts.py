"""Versioned prompt builders shared by train, evaluation and inference."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from uml_schema import (
    PROMPT_VERSION,
    build_class_messages,
    build_edit_messages,
    build_repair_messages,
    build_usecase_messages,
)
from uml_schema.prompts import QWEN_NO_THINK_DIRECTIVE, modelling_policy

ROOT = Path(__file__).resolve().parents[1]
REPO_ML = ROOT.parent
SAMPLE = json.loads((ROOT / "samples" / "sample_001.json").read_text(encoding="utf-8"))
SNAPSHOTS = json.loads(
    (Path(__file__).parent / "fixtures" / "prompt_snapshots.json").read_text(encoding="utf-8")
)


def _bytes(messages: list[dict[str, str]]) -> bytes:
    return json.dumps(
        messages,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _reverse_keys(value):
    if isinstance(value, dict):
        return {key: _reverse_keys(value[key]) for key in reversed(value)}
    if isinstance(value, list):
        return [_reverse_keys(item) for item in value]
    return value


def _snapshot_cases():
    errors = [
        {"code": "missing-endpoint", "path": "usecase.relations[r1]", "message": "a1 -> uc99"},
        {"code": "orphan-usecase", "path": "usecase.useCases[uc1]", "message": "not reachable"},
    ]
    return {
        "usecase": build_usecase_messages(SAMPLE["requirements"]),
        "class": build_class_messages(SAMPLE["requirements"], SAMPLE["usecase"]),
        "edit": build_edit_messages(
            SAMPLE["requirements"],
            SAMPLE["class"],
            "Add a Payment class and relate it to Loan.",
        ),
        "repair": build_repair_messages(SAMPLE["requirements"], SAMPLE["usecase"], errors),
    }


def test_prompt_version_and_snapshots_are_byte_exact():
    assert SNAPSHOTS["promptVersion"] == PROMPT_VERSION == "1.2.0"
    for task, messages in _snapshot_cases().items():
        payload = _bytes(messages)
        assert len(payload) == SNAPSHOTS["tasks"][task]["bytes"]
        assert hashlib.sha256(payload).hexdigest() == SNAPSHOTS["tasks"][task]["sha256"]


def test_builders_are_deterministic_and_json_serialization_is_key_order_stable():
    assert build_usecase_messages(SAMPLE["requirements"]) == build_usecase_messages(
        SAMPLE["requirements"]
    )
    assert build_class_messages(SAMPLE["requirements"], SAMPLE["usecase"]) == build_class_messages(
        SAMPLE["requirements"], _reverse_keys(SAMPLE["usecase"])
    )
    assert build_edit_messages(
        SAMPLE["requirements"], SAMPLE["class"], "Rename Loan to Borrowing."
    ) == build_edit_messages(
        SAMPLE["requirements"], _reverse_keys(SAMPLE["class"]), "Rename Loan to Borrowing."
    )


def test_class_builder_rejects_a_class_diagram_as_usecase_context():
    with pytest.raises(ValueError, match="Use Case Diagram"):
        build_class_messages(SAMPLE["requirements"], SAMPLE["class"])


def test_xml_tag_content_is_escaped_without_changing_tag_structure():
    messages = build_edit_messages(
        "Keep A < B & C > D.",
        SAMPLE["usecase"],
        "Rename Search <Browse> & preserve all IDs.",
    )
    user = messages[1]["content"]
    assert "<requirements>\nKeep A &lt; B &amp; C &gt; D.\n</requirements>" in user
    assert "<instruction>\nRename Search &lt;Browse&gt; &amp; preserve all IDs.\n</instruction>" in user
    assert user.count("<requirements>") == user.count("</requirements>") == 1
    assert user.count("<instruction>") == user.count("</instruction>") == 1


@pytest.mark.parametrize("diagram_type", ["usecase", "class"])
@pytest.mark.parametrize(
    "instruction",
    [
        "Create one new element without changing existing IDs.",
        "Update one existing element and preserve all unrelated content.",
        "Delete one element and cascade dependent relations and constraints.",
        "Create, update and delete the requested elements in one edit.",
    ],
)
def test_edit_contract_covers_crud_for_both_diagram_types(diagram_type: str, instruction: str):
    messages = build_edit_messages(SAMPLE["requirements"], SAMPLE[diagram_type], instruction)
    system, user = (message["content"] for message in messages)
    assert f"<diagram_type>{diagram_type}</diagram_type>" in user
    assert "Return the complete edited diagram, not a patch." in system
    assert "Preserve every unrelated ID and value" in system
    assert "cascade deletions to dependent relations and constraints" in system
    assert instruction in user


def test_repair_includes_full_ordered_errors_and_accepts_empty_semantic_errors():
    errors = [
        {"code": "first", "path": "class.classes[c1]", "message": "one"},
        {"code": "second", "path": "class.relations[e2]", "message": "two"},
    ]
    messages = build_repair_messages(SAMPLE["requirements"], SAMPLE["class"], errors)
    escaped = json.dumps(errors, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    assert f"<errors>\n{escaped}\n</errors>" in messages[1]["content"]

    semantic = build_repair_messages(SAMPLE["requirements"], SAMPLE["usecase"], [])
    assert "<errors>\n[]\n</errors>" in semantic[1]["content"]
    assert "an empty error array means repair a semantic fault" in semantic[0]["content"]


def test_repair_can_infer_type_from_error_path_when_structure_is_missing():
    broken = {"schemaVersion": "1.2", "relations": [], "constraints": []}
    messages = build_repair_messages(
        "A system has one class.",
        broken,
        [{"code": "schema", "path": "class.classes", "message": "Field required"}],
    )
    assert "<diagram_type>class</diagram_type>" in messages[1]["content"]


def test_every_task_forbids_non_ir_output_and_disables_qwen_thinking():
    forbidden = (
        "no Markdown or code fences, prose, explanation, summary, change log, action envelope, patch or layout coordinates"
    )
    for messages in _snapshot_cases().values():
        assert forbidden in messages[0]["content"]
        assert "User-visible change notifications are computed outside the model." in messages[0]["content"]
        assert messages[1]["content"].endswith(QWEN_NO_THINK_DIRECTIVE)
        assert QWEN_NO_THINK_DIRECTIVE == "/no_think"


def test_prompt_policy_is_read_from_the_marked_readme_section():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    expected = readme.split("<!-- PROMPT_POLICY_START -->", 1)[1].split(
        "<!-- PROMPT_POLICY_END -->", 1
    )[0].strip()
    assert modelling_policy() == expected
    assert "A method must represent behaviour stated in the requirements." in expected
    assert "Do not turn every actor into a class mechanically." in expected
    assert "Model business/domain concepts only." in expected
    assert "timestamp set exactly once by the event that creates that record" in expected
    assert "one category, one target and one coherent rule" in expected


def test_prompt_spec_is_the_only_prompt_template_source():
    prompt_files = sorted(
        path.name for path in (REPO_ML / "prompts").iterdir() if path.suffix in {".json", ".md", ".txt"}
    )
    assert prompt_files == ["prompt_spec.json"]


@pytest.mark.parametrize("builder", [build_usecase_messages])
def test_required_text_rejects_blank(builder):
    with pytest.raises(ValueError, match="must not be blank"):
        builder("   ")
