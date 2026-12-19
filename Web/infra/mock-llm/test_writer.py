"""The mock's requirements writer (alias `uml-writer`). Run: `py -m pytest -q infra/mock-llm` in Web/ (with the AI
service's virtual environment, or any Python 3.11 with pytest). The fine-tuned-model side of the mock is tested by
services/ai/tests/test_mock_llm.py against the AI service's real prompts."""

from __future__ import annotations

import importlib.util
import json
import threading
import urllib.request
from collections.abc import Iterator
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import ModuleType

import pytest

SERVER = Path(__file__).with_name("server.py")
SAMPLE = Path(__file__).resolve().parents[3] / "ml" / "schema" / "samples" / "sample_011.json"
CLARIFY_SYSTEM = 'Answer only with JSON {"questions": [{"id", "text", "suggestions"}]}.'


@pytest.fixture(scope="module")
def mock() -> ModuleType:
    spec = importlib.util.spec_from_file_location("mock_llm_server_writer", SERVER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def ask(system: str, user: str) -> list[dict[str, str]]:
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def test_clarify_answers_three_questions_in_the_request_language(mock: ModuleType):
    task, content = mock.writer_answer(ask(CLARIFY_SYSTEM, "<request>a bike rental system</request>"))
    questions = json.loads(content)["questions"]
    assert task == "clarify"
    assert [q["id"] for q in questions] == ["q1", "q2", "q3"]
    assert all(q["text"] and 1 <= len(q["suggestions"]) <= 4 for q in questions)
    _, content = mock.writer_answer(ask(CLARIFY_SYSTEM, "<request>tạo cho tôi sơ đồ thuê xe đạp</request>"))
    assert json.loads(content)["questions"][0]["text"] == "Ai sử dụng hệ thống?"


def test_clarify_markers(mock: ModuleType):
    _, content = mock.writer_answer(ask(CLARIFY_SYSTEM, "<request>bikes [mock:no-questions]</request>"))
    assert json.loads(content) == {"questions": []}
    _, content = mock.writer_answer(ask(CLARIFY_SYSTEM, "<request>bikes [mock:bad-json]</request>"))
    with pytest.raises(json.JSONDecodeError):
        json.loads(content)


def test_draft_has_the_training_shape_and_length(mock: ModuleType):
    for request, heading in (("bikes", "Rider Workflow:"), ("thuê xe đạp", "Quy trình của người thuê xe:")):
        task, text = mock.writer_answer(ask("Write the requirements.", f"<request>{request}</request>"))
        assert task == "draft"
        assert text.startswith(heading)
        assert "<think>" not in text and not text.lstrip().startswith("{")
        assert 150 <= len(text.split()) <= 350, len(text.split())


def test_answers_mean_draft_even_when_the_questions_are_quoted(mock: ModuleType):
    user = '<request>bikes</request>\n<answers>"questions" asked: who? → riders</answers>'
    assert mock.writer_answer(ask("Write the requirements.", user))[0] == "draft"


def test_draft_markers(mock: ModuleType):
    _, text = mock.writer_answer(ask("Write.", "<request>bikes [mock:json-draft]</request>"))
    assert json.loads(text)["requirements"].startswith("Rider Workflow:")
    _, text = mock.writer_answer(ask("Write.", "<request>bikes [mock:short-draft]</request>"))
    assert len(text.split()) < 120


CHECK_SYSTEM = "Check the requirements inside <draft> and </draft> for three faults."


def check_turn(draft: str, request: str = "bikes") -> str:
    escaped = draft.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return f"<request>\n{request}\n</request>\n<draft>\n{escaped}\n</draft>\n/no_think"


def test_check_returns_the_draft_unchanged_by_default(mock: ModuleType):
    draft = "Rider Workflow:\n* Riders rent bikes & pay <online>."
    task, text = mock.writer_answer(ask(CHECK_SYSTEM, check_turn(draft)))
    assert (task, text) == ("check", draft)


def test_check_markers(mock: ModuleType):
    for language, request in (("en", "bikes"), ("vi", "thuê xe đạp")):
        draft = mock.WRITER_DRAFT[language]
        _, changed = mock.writer_answer(ask(CHECK_SYSTEM, check_turn(draft, f"{request} [mock:check-changes]")))
        assert changed == mock.WRITER_CHECKED[language] != draft
        assert changed.startswith(draft.split("\n", 1)[0]) and 150 <= len(changed.split()) <= 350
        assert len(changed.splitlines()) == len(draft.splitlines()) + 1
    _, as_json = mock.writer_answer(ask(CHECK_SYSTEM, check_turn("Rider Workflow:", "bikes [mock:check-json]")))
    assert json.loads(as_json) == {"requirements": "Rider Workflow:"}
    _, short = mock.writer_answer(ask(CHECK_SYSTEM, check_turn("Rider Workflow:", "bikes [mock:check-short]")))
    assert short == mock.WRITER_CHECK_NO_FAULTS


def test_a_draft_request_is_not_a_check(mock: ModuleType):
    # The draft prompt never has a <draft> block in its user turn, even when the system prompt names the tag.
    assert mock.writer_answer(ask(CHECK_SYSTEM, "<request>bikes</request>"))[0] == "draft"


@pytest.fixture(scope="module")
def url(mock: ModuleType) -> Iterator[str]:
    mock.Handler.sample = mock.load_sample(str(SAMPLE))
    server = ThreadingHTTPServer(("127.0.0.1", 0), mock.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def chat(url: str, body: dict) -> list[dict]:
    request = urllib.request.Request(  # noqa: S310 - local test server
        f"{url}/api/chat", data=json.dumps(body).encode(), headers={"content-type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310 - local test server
        return [json.loads(line) for line in response.read().decode().splitlines() if line.strip()]


def test_http_lists_the_models_and_routes_by_model(mock: ModuleType, url: str):
    with urllib.request.urlopen(f"{url}/api/tags", timeout=10) as response:  # noqa: S310 - local test server
        names = [m["name"] for m in json.load(response)["models"]]
    assert names == [mock.MODEL, mock.WRITER_MODEL, mock.WRITER_FT_MODEL]
    messages = ask("Write the requirements.", "<request>bikes</request>")
    lines = chat(url, {"model": mock.WRITER_MODEL, "messages": messages, "think": False, "stream": True})
    assert "".join(line["message"]["content"] for line in lines) == mock.WRITER_DRAFT["en"]
    assert lines[-1]["done"] is True and lines[-1]["eval_count"] > 0
    # The same request to the fine-tuned model's name is a generate request: diagram JSON.
    (final,) = chat(url, {"model": mock.MODEL, "messages": messages, "think": False})
    assert json.loads(final["message"]["content"])["schemaVersion"] == "1.2"


def test_http_writer_thinks_aloud_without_think_false(mock: ModuleType, url: str):
    messages = ask("Write the requirements.", "<request>bikes</request>")
    (final,) = chat(url, {"model": mock.WRITER_MODEL, "messages": messages})
    assert final["message"]["content"].startswith("<think>")
    assert final["message"]["content"].endswith(mock.WRITER_DRAFT["en"])


SPLIT_SYSTEM = 'Split the edit message. Answer only with JSON {"steps": ["..."]}.'


def test_split_cuts_the_message_at_lines_bullets_and_semicolons(mock: ModuleType):
    request = "1. Thêm actor Kế toán; [mock:rename] đổi tên use case\n- xoá   lớp Fine\n\n"
    task, content = mock.writer_answer(ask(SPLIT_SYSTEM, f"<request>\n{request}\n</request>\n/no_think"))
    assert task == "split"
    assert json.loads(content) == {"steps": ["Thêm actor Kế toán", "[mock:rename] đổi tên use case", "xoá lớp Fine"]}


def test_split_markers(mock: ModuleType):
    user = "<request>\nadd an actor; remove a class {marker}\n</request>"
    _, bad = mock.writer_answer(ask(SPLIT_SYSTEM, user.format(marker="[mock:split-bad]")))
    _, one = mock.writer_answer(ask(SPLIT_SYSTEM, user.format(marker="[mock:split-one]")))
    with pytest.raises(json.JSONDecodeError):
        json.loads(bad)
    assert json.loads(one) == {"steps": ["add an actor; remove a class [mock:split-one]"]}


# --- fine-tuned writer (alias uml-writer-ft, W15.4) ------------------------------------------------------------------

PROMPT_FILE = Path(__file__).resolve().parents[3] / "ml" / "prompts" / "writer_ft.json"


def ft_messages(request: str, language: str) -> list[dict[str, str]]:
    """The fine-tuned writer's prompt as ml/prompts/writer_ft.json renders it (no answers)."""

    spec = json.loads(PROMPT_FILE.read_text(encoding="utf-8"))
    escaped = request.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    system = spec["system"].replace("${language}", spec["languages"][language])
    lines = [line.replace("${request}", escaped) for line in spec["user"]["request"]]
    return ask(system, spec["user"]["join"].join([*lines, spec["user"]["last"]]))


@pytest.mark.parametrize(("language", "request_text"), [("en", "a shop <for> bikes & parts"), ("vi", "tiệm sửa xe")])
def test_ft_writer_answers_the_text_with_the_request_in_its_last_bullet(
    mock: ModuleType, language: str, request_text: str
):
    task, content = mock.writer_ft_answer(ft_messages(request_text, language))
    assert task == "draft-ft"
    assert content.startswith(mock.WRITER_DRAFT[language])
    assert content.splitlines()[-1] == mock.WRITER_FT_ECHO[language].format(request=request_text)
    # Two requests, two texts: no cached prompt is shared by two jobs of an evaluation run.
    assert mock.writer_ft_answer(ft_messages(request_text + " please", language))[1] != content


def test_ft_writer_markers(mock: ModuleType):
    task, content = mock.writer_ft_answer(ft_messages("bikes [mock:json-draft]", "en"))
    assert task == "draft-ft" and json.loads(content)["requirements"] == mock.WRITER_DRAFT["en"]
    assert mock.writer_ft_answer(ft_messages("bikes [mock:short-draft]", "en"))[1] == mock.WRITER_SHORT_DRAFT["en"]


def test_http_ft_writer_is_routed_by_model_and_needs_think_false(mock: ModuleType, url: str):
    messages = ft_messages("bike rental", "en")
    lines = chat(url, {"model": mock.WRITER_FT_MODEL, "messages": messages, "think": False, "stream": True})
    assert "".join(line["message"]["content"] for line in lines).endswith("* The system was asked for as: bike rental")
    # Like the fine-tuned diagram model: junk first without think: false (KI-054).
    (final,) = chat(url, {"model": mock.WRITER_FT_MODEL, "messages": messages})
    assert final["message"]["content"].startswith("/json")
