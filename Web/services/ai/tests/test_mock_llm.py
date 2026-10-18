"""The deterministic model of the end-to-end stack (Web/infra/mock-llm/server.py): what it answers to the very prompts
this service builds, and that every answer passes the service's own acceptance."""

from __future__ import annotations

import importlib.util
import json
import threading
import urllib.request
from collections.abc import Iterator
from http.server import ThreadingHTTPServer
from types import ModuleType

import pytest
from uml_schema import lint_class, lint_usecase
from uml_schema.prompts import (
    build_class_messages,
    build_edit_messages,
    build_repair_messages,
    build_usecase_messages,
)

from app.pipeline import output_gate
from tests.model_fakes import REPO_ROOT, SAMPLES, sample

SERVER = REPO_ROOT / "Web" / "infra" / "mock-llm" / "server.py"
SAMPLE = sample("sample_011")
REQUIREMENTS = SAMPLE["requirements"]


@pytest.fixture(scope="module")
def mock() -> ModuleType:
    spec = importlib.util.spec_from_file_location("mock_llm_server", SERVER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def content(mock: ModuleType, messages) -> tuple[str, dict]:
    task, text = mock.answer(messages, mock.load_sample(str(SAMPLES / "sample_011.json")))
    return task, output_gate.accept(text, max_bytes=200_000)


def test_generation_answers_are_the_sample(mock: ModuleType):
    assert content(mock, build_usecase_messages(REQUIREMENTS)) == ("usecase", SAMPLE["usecase"])
    assert content(mock, build_class_messages(REQUIREMENTS, SAMPLE["usecase"])) == ("class", SAMPLE["class"])


@pytest.mark.parametrize("kind", ["usecase", "class"])
def test_edit_adds_one_element_and_keeps_everything_else(mock: ModuleType, kind: str):
    current = SAMPLE[kind]
    task, edited = content(mock, build_edit_messages(REQUIREMENTS, current, "Add a reviewer."))
    assert task == "edit"
    assert (lint_usecase if kind == "usecase" else lint_class)(edited) == []
    nodes = "actors" if kind == "usecase" else "classes"
    assert edited[nodes][: len(current[nodes])] == current[nodes]
    assert len(edited[nodes]) == len(current[nodes]) + 1
    assert edited["relations"][: len(current["relations"])] == current["relations"]
    assert len(edited["relations"]) == len(current["relations"]) + 1
    # Editing the edited diagram again still lints: the names stay unique.
    _, twice = content(mock, build_edit_messages(REQUIREMENTS, edited, "Again."))
    assert (lint_usecase if kind == "usecase" else lint_class)(twice) == []


def test_repair_answers_the_sample_of_that_kind(mock: ModuleType):
    broken = json.loads(json.dumps(SAMPLE["class"]))
    errors = [{"code": "naming", "path": "class.classes[c1]", "message": "x"}]
    assert content(mock, build_repair_messages(REQUIREMENTS, broken, errors)) == ("repair", SAMPLE["class"])


def test_prose_marker_produces_an_answer_the_service_rejects(mock: ModuleType):
    _, text = mock.answer(build_usecase_messages("[mock:prose] " + REQUIREMENTS), SAMPLE)
    with pytest.raises(output_gate.OutputRejected):
        output_gate.accept(text, max_bytes=200_000)


@pytest.fixture
def server(mock: ModuleType) -> Iterator[str]:
    mock.Handler.sample = SAMPLE
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), mock.Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def _chat(base: str, body: dict) -> dict:
    request = urllib.request.Request(f"{base}/api/chat", data=json.dumps(body).encode(), method="POST")
    with urllib.request.urlopen(request, timeout=5) as response:
        return json.load(response)


def test_ollama_api_and_the_think_flag(server: str):
    with urllib.request.urlopen(f"{server}/api/tags", timeout=5) as response:
        assert json.load(response)["models"][0]["name"] == "uml-mock:latest"
    messages = build_usecase_messages(REQUIREMENTS)
    good = _chat(server, {"model": "uml-mock:latest", "messages": messages, "think": False})
    assert json.loads(good["message"]["content"]) == SAMPLE["usecase"]
    assert good["done"] is True
    assert good["prompt_eval_count"] > 0 and good["eval_count"] > 0
    # Without think:false the answer is the junk the fine-tuned model gives (KI-054).
    bad = _chat(server, {"model": "uml-mock:latest", "messages": messages})
    assert bad["message"]["content"].startswith("/json")


def _ids(diagram: dict) -> set[str]:
    return {i["id"] for c in ("actors", "useCases", "classes", "relations", "constraints") for i in diagram.get(c, [])}


@pytest.mark.parametrize("kind", ["usecase", "class"])
def test_crud_markers_give_lint_clean_edits(mock: ModuleType, kind: str):
    from app.pipeline.autofix import cascade_deletes

    lint = lint_usecase if kind == "usecase" else lint_class
    nodes = "actors" if kind == "usecase" else "classes"
    original = SAMPLE[kind]
    created = mock.edit(original, "Add one.")
    renamed = mock.edit(created, "[mock:rename] Rename it.")
    deleted = mock.edit(renamed, "[mock:delete] Remove it.")
    mixed = mock.edit(renamed, "[mock:mixed] Everything at once.")

    assert lint(created) == [] and lint(renamed) == []
    # Rename keeps every id; only a name changes.
    assert _ids(renamed) == _ids(created)
    assert renamed != created
    # Delete removes the mock's element and leaves its relation for the service's cascade.
    assert len(deleted[nodes]) == len(original[nodes])
    assert lint(deleted) != []
    cascaded, fixes = cascade_deletes(kind, renamed, deleted)
    assert lint(cascaded) == [] and fixes
    # Mixed: delete + update + create; the new element never reuses a deleted id.
    cascaded_mixed, _ = cascade_deletes(kind, renamed, mixed)
    assert lint(cascaded_mixed) == []
    added = _ids(mixed) - _ids(renamed)
    assert added and not added & (_ids(renamed) - _ids(mixed))
    assert {n["name"] for n in mixed[nodes]} - {n["name"] for n in renamed[nodes]}


def test_rename_skips_classes_used_through_list_types(mock: ModuleType):
    diagram = {
        "classes": [
            {"id": "c1", "name": "Order", "kind": "class", "attributes": [], "methods": []},
            {
                "id": "c2",
                "name": "Cart",
                "kind": "class",
                "methods": [],
                "attributes": [{"name": "orders", "type": "List<Order>", "visibility": "private"}],
            },
        ]
    }
    assert mock._type_names(diagram) == {"Order"}
