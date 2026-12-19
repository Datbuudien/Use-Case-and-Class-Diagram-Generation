"""POST /ai/requirements/clarify and /draft through the app (LiteLLM mocked with respx): questions, the draft stream,
refusal and retry, permissions, quota and usage events — and that a client going away stops the model call."""

from __future__ import annotations

import asyncio
import contextlib
import json
from pathlib import Path
from typing import Any
from uuid import UUID

import fakeredis
import httpx
import pytest

from app.clients.litellm import LiteLLMClient
from app.clients.project import ProjectClient
from app.usage.events import NoEvents
from app.usage.meter import Meter, Prices
from app.usage.quota import Quota, limit_key, quota_key
from app.writer import prompts
from app.writer.ft_prompt import WriterFtPromptError, load_ft_prompt
from app.writer.output import word_count
from app.writer.service import DraftInput, WriterService
from tests.conftest import (
    INTERNAL_TOKEN,
    LITELLM_URL,
    PROJECT_URL,
    FakeServices,
    HarnessFactory,
    RecordingEvents,
    Signer,
    bearer,
    new_ids,
    parse_sse,
)
from tests.model_fakes import REPO_ROOT, FakeLLM

# The `model_info.id` of the writer's deployment in infra/litellm/config.yaml, and of the fine-tuned writer's.
WRITER_MODEL = "uml-writer-ollama"
FT_MODEL = "uml-writer-ft-ollama"
FT_PROMPT_FILE = REPO_ROOT / "ml" / "prompts" / "writer_ft.json"
# What FakeLLM reports for a plain JSON answer.
CALL_TOKENS = 1500

DRAFT_EN = (
    "Member Workflow:\n"
    "* Members have a name, an email address and a phone number.\n"
    "* A member borrows an available copy of a book, which records the loan date and the due date.\n"
    "* A member returns a borrowed copy, which ends the loan.\n\n"
    "Librarian Workflow:\n"
    "* Librarians have a name and an employee number.\n"
    "* A librarian adds books to the catalogue with a title, an author and an ISBN.\n"
    "* A librarian registers copies of a book, each with a barcode and a status of AVAILABLE or ON_LOAN.\n\n"
    "Business Rules:\n"
    "* A member can have at most five open loans.\n"
    "* Only an AVAILABLE copy can be borrowed; borrowing sets it to ON_LOAN and returning sets it back.\n"
    "* A loan lasts fourteen days.\n"
    "* A member with an overdue loan cannot borrow until it is returned.\n"
    "* Each copy belongs to exactly one book.\n"
    "* Each loan records the member, the copy, the loan date, the due date and the return date.\n"
    "* The catalogue lists every book with the number of copies AVAILABLE."
)
# The draft's own behaviour, without writer-1.1's self-check call after it (tested in its own section below).
DRAFT_ONLY = {"writer_check": False}
# What a self-check that finds a fault answers: the draft with one action bullet more.
CHECKED_EN = DRAFT_EN.replace(
    "* A librarian adds books to the catalogue with a title, an author and an ISBN.\n",
    "* A librarian adds books to the catalogue with a title, an author and an ISBN.\n"
    "* A librarian lifts the borrowing block of a member once the overdue loan is returned.\n",
)
QUESTIONS = {
    "questions": [
        {"id": "q1", "text": "Who uses the system?", "suggestions": ["Members", "Librarians"]},
        {"id": "q2", "text": "Which tasks matter most?", "suggestions": ["Borrow books", "Return books", "Reserve"]},
        {"id": "q3", "text": "Any rules?", "suggestions": ["Loan limit", "Late fees"]},
    ]
}


def sse_answer(*pieces: str, tokens: tuple[int, int] = (900, 250), deployment: str = WRITER_MODEL) -> httpx.Response:
    """A streamed LiteLLM answer, in pieces, as the AI service receives it from the proxy."""

    chunks: list[dict[str, Any]] = [{"model": "uml-writer", "choices": [{"delta": {"content": p}}]} for p in pieces]
    chunks.append(
        {"model": "uml-writer", "choices": [], "usage": {"prompt_tokens": tokens[0], "completion_tokens": tokens[1]}}
    )
    body = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
    return httpx.Response(
        200,
        headers={"content-type": "text/event-stream", "x-litellm-model-id": deployment},
        content=body.encode("utf-8"),
    )


def pieces_of(text: str, size: int = 37) -> list[str]:
    return [text[i : i + size] for i in range(0, len(text), size)]


@pytest.fixture
def harness(harness: HarnessFactory) -> HarnessFactory:
    """Most tests below are about writer-1.1 (draft, retry, self-check), so they pin it: the service's default is the
    fine-tuned writer since W15.4. A test that passes `writer_prompt` gets that writer instead."""

    def start(*args: Any, **overrides: Any):
        overrides.setdefault("writer_prompt", "writer-1.1")
        return harness(*args, **overrides)

    return start


@pytest.fixture
def llm() -> FakeLLM:
    return FakeLLM(model=WRITER_MODEL)


@pytest.fixture
def mocked(fakes: FakeServices, llm: FakeLLM) -> FakeServices:
    fakes.router.post(f"{LITELLM_URL}/v1/chat/completions").mock(side_effect=llm.handle)
    return fakes


def member(fakes: FakeServices, signer: Signer, role: str = "editor") -> tuple[UUID, UUID, dict[str, str]]:
    project_id, user_id = new_ids()
    fakes.grant(project_id, user_id, role)
    return project_id, user_id, bearer(signer.token(user_id))


def body(project_id: UUID, prompt: str = "Create a library system", language: str = "en", **extra: Any) -> dict:
    return {"projectId": str(project_id), "prompt": prompt, "language": language, **extra}


async def draft(h, project_id: UUID, headers: dict[str, str], **extra: Any):
    response = await asyncio.wait_for(
        h.client.post("/ai/requirements/draft", json=body(project_id, **extra), headers=headers), timeout=10
    )
    return response, parse_sse(response.text) if response.status_code == 200 else []


def usage(h) -> list[dict[str, Any]]:
    return h.events.of("usage.recorded")


# --- clarify --------------------------------------------------------------------------------------------------------


async def test_clarify_returns_three_questions_and_records_the_call(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer
):
    llm.queue(json.dumps(QUESTIONS))
    project_id, user_id, headers = member(mocked, signer)
    async with harness() as h:
        response = await h.client.post("/ai/requirements/clarify", json=body(project_id), headers=headers)
        assert response.status_code == 200, response.text
        assert response.json() == QUESTIONS
        sent = llm.requests[0]
        assert sent["model"] == "uml-writer"
        assert sent["reasoning_effort"] == "none"  # thinking off, as for the fine-tuned model (KI-099)
        assert sent["max_tokens"] == 512 and sent["stream"] is True
        assert "<request>\nCreate a library system\n</request>" in sent["messages"][1]["content"]
        (event,) = usage(h)
        assert event["step"] == "clarify" and event["attempt"] == 0
        assert event["requestedModel"] == "uml-writer" and event["model"] == WRITER_MODEL
        assert event["jobId"] is None and event["projectId"] == str(project_id) and event["userId"] == str(user_id)
        assert (event["status"], event["outcome"], event["tokensIn"], event["tokensOut"]) == (
            "ok",
            "accepted",
            1200,
            300,
        )
        assert int(await h.redis.get(quota_key(user_id))) == CALL_TOKENS


async def test_clarify_answers_no_questions_for_a_specific_request(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer
):
    llm.queue('{"questions": []}')
    project_id, _, headers = member(mocked, signer)
    async with harness() as h:
        response = await h.client.post(
            "/ai/requirements/clarify", json=body(project_id, "Hệ thống thư viện cho độc giả", "vi"), headers=headers
        )
        assert response.status_code == 200 and response.json() == {"questions": []}
        assert "tiếng Việt" in llm.requests[0]["messages"][0]["content"]


async def test_bad_json_is_asked_again_then_falls_back_to_no_questions(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer
):
    llm.queue("Sure! Here are a few questions to understand your system better.", '{"questions": [{"text": ')
    project_id, user_id, headers = member(mocked, signer)
    async with harness() as h:
        response = await h.client.post("/ai/requirements/clarify", json=body(project_id), headers=headers)
        assert response.status_code == 200 and response.json() == {"questions": []}
        assert len(llm.requests) == 2
        retry = llm.requests[1]
        assert retry["cache"] == {"no-cache": True}
        assert retry["messages"][2] == {
            "role": "assistant",
            "content": "Sure! Here are a few questions to understand your system better.",
        }
        assert "no JSON object" in retry["messages"][3]["content"]
        events = usage(h)
        assert [(e["attempt"], e["outcome"], e["errorCode"]) for e in events] == [
            (0, "rejected", "output.invalid_json"),
            (1, "rejected", "output.invalid_json"),
        ]
        # Both calls cost tokens, refused or not.
        assert int(await h.redis.get(quota_key(user_id))) == 2 * CALL_TOKENS


async def test_bad_json_then_good_answer_gives_the_questions(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer
):
    llm.queue('{"question": []}', json.dumps(QUESTIONS))
    project_id, _, headers = member(mocked, signer)
    async with harness() as h:
        response = await h.client.post("/ai/requirements/clarify", json=body(project_id), headers=headers)
        assert len(response.json()["questions"]) == 3
        assert [e["outcome"] for e in usage(h)] == ["rejected", "accepted"]


async def test_model_failure_gives_no_questions_and_an_error_event(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer
):
    llm.queue(httpx.Response(500, json={"error": "boom"}))
    project_id, user_id, headers = member(mocked, signer)
    async with harness() as h:
        response = await h.client.post("/ai/requirements/clarify", json=body(project_id), headers=headers)
        assert response.status_code == 200 and response.json() == {"questions": []}
        (event,) = usage(h)
        assert (event["status"], event["outcome"], event["errorCode"]) == ("error", "error", "model-error")
        assert event["model"] == "uml-writer" and event["tokensIn"] == 0
        assert await h.redis.get(quota_key(user_id)) is None


async def test_cached_answer_is_announced_but_not_charged(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer
):
    llm.cached_calls = {0}
    llm.queue('{"questions": []}')
    project_id, user_id, headers = member(mocked, signer)
    async with harness() as h:
        await h.client.post("/ai/requirements/clarify", json=body(project_id), headers=headers)
        assert usage(h)[0]["cacheHit"] is True
        assert await h.redis.get(quota_key(user_id)) is None


# --- draft ----------------------------------------------------------------------------------------------------------


async def test_draft_streams_deltas_then_done(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer
):
    llm.queue(sse_answer(*pieces_of(DRAFT_EN)))
    project_id, user_id, headers = member(mocked, signer)
    async with harness(**DRAFT_ONLY) as h:
        response, events = await draft(h, project_id, headers)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        assert response.headers["x-accel-buffering"] == "no"
        names = [e.event for e in events]
        assert names[-1] == "done" and set(names[:-1]) == {"delta"} and len(names) > 3
        streamed = "".join(e.data["text"] for e in events[:-1])
        done = events[-1].data
        assert streamed.strip() == done["text"] == DRAFT_EN
        assert done["words"] == word_count(DRAFT_EN)
        assert (done["model"], done["tokensIn"], done["tokensOut"], done["warnings"]) == (WRITER_MODEL, 900, 250, [])
        assert (done["promptVersion"], done["check"]) == ("writer-1.1", None)
        sent = llm.requests[0]
        assert sent["model"] == "uml-writer" and sent["reasoning_effort"] == "none" and sent["max_tokens"] == 1536
        (event,) = usage(h)
        assert (event["step"], event["outcome"], event["jobId"]) == ("draft", "accepted", None)
        assert int(await h.redis.get(quota_key(user_id))) == 1150


async def test_answers_reach_the_prompt_and_blank_ones_are_left_out(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer
):
    llm.queue(DRAFT_EN)
    project_id, _, headers = member(mocked, signer)
    answers = [
        {"questionId": "q1", "question": "Who uses it?", "answer": "Members <and> librarians"},
        {"questionId": "q2", "question": "Which tasks?", "answer": "   "},
    ]
    async with harness(**DRAFT_ONLY) as h:
        _, events = await draft(h, project_id, headers, answers=answers)
        assert events[-1].event == "done"
        user = llm.requests[0]["messages"][1]["content"]
        assert "<answers>\nQuestion: Who uses it?\nAnswer: Members &lt;and&gt; librarians\n</answers>" in user
        assert "Which tasks?" not in user


async def test_json_draft_is_refused_and_asked_again(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer
):
    llm.queue(sse_answer('{"requirements": ', '"Member Workflow: ..."}'), sse_answer(*pieces_of(DRAFT_EN)))
    project_id, _, headers = member(mocked, signer)
    async with harness(**DRAFT_ONLY) as h:
        _, events = await draft(h, project_id, headers)
        # Nothing of the JSON answer was shown, so there is nothing to reset.
        assert [e.event for e in events if e.event != "delta"] == ["done"]
        assert "".join(e.data["text"] for e in events if e.event == "delta").strip() == DRAFT_EN
        retry = llm.requests[1]
        assert retry["cache"] == {"no-cache": True}
        assert "Your answer was JSON, not plain text." in retry["messages"][-1]["content"]
        assert [(e["attempt"], e["outcome"], e["errorCode"]) for e in usage(h)] == [
            (0, "rejected", "output.json"),
            (1, "accepted", None),
        ]


async def test_prose_then_json_is_reset_before_the_retry(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer
):
    llm.queue(
        sse_answer("Here are the requirements:\n", '```json\n{"actors": []}\n```'), sse_answer(*pieces_of(DRAFT_EN))
    )
    project_id, _, headers = member(mocked, signer)
    async with harness(**DRAFT_ONLY) as h:
        _, events = await draft(h, project_id, headers)
        names = [e.event for e in events]
        reset = names.index("reset")
        assert events[reset].data == {"reason": "output.json"}
        assert "".join(e.data["text"] for e in events[reset:] if e.event == "delta").strip() == DRAFT_EN
        assert names[-1] == "done"


async def test_json_twice_ends_with_invalid_output(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer
):
    llm.queue('{"requirements": "a"}', '```json\n{"requirements": "b"}\n```')
    project_id, _, headers = member(mocked, signer)
    async with harness() as h:
        _, events = await draft(h, project_id, headers)
        assert [e.event for e in events] == ["error"]
        assert events[0].data["code"] == "invalid-output"
        assert [e["outcome"] for e in usage(h)] == ["rejected", "rejected"]


async def test_think_block_and_fence_never_reach_the_client(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer
):
    llm.queue(
        sse_answer("<think>\nThe user wants", " a library.\n</think>\n\n```text\n", *pieces_of(DRAFT_EN), "\n```")
    )
    project_id, _, headers = member(mocked, signer)
    async with harness(**DRAFT_ONLY) as h:
        _, events = await draft(h, project_id, headers)
        streamed = "".join(e.data["text"] for e in events if e.event == "delta")
        assert "<think>" not in streamed and "```" not in streamed and "The user wants" not in streamed
        assert events[-1].data["text"] == DRAFT_EN


async def test_short_draft_is_delivered_with_a_length_warning(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer
):
    short = "Member Workflow:\n* Members borrow books.\n\nBusiness Rules:\n* At most five loans."
    llm.queue(short)
    project_id, _, headers = member(mocked, signer)
    async with harness(**DRAFT_ONLY) as h:
        _, events = await draft(h, project_id, headers)
        done = events[-1]
        assert done.event == "done" and done.data["text"] == short
        assert done.data["warnings"] == [
            {"code": "length", "message": "the text has 13 words; 150 to 350 are expected"}
        ]


async def test_model_timeout_ends_with_an_error_and_is_recorded(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer
):
    llm.queue(httpx.ReadTimeout("slow"))
    project_id, _, headers = member(mocked, signer)
    async with harness() as h:
        _, events = await draft(h, project_id, headers)
        assert [e.event for e in events] == ["error"] and events[0].data["code"] == "model-timeout"
        (event,) = usage(h)
        assert (event["step"], event["status"], event["outcome"]) == ("draft", "timeout", "timeout")


async def test_quota_used_up_by_the_first_attempt_stops_the_retry(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer
):
    llm.queue('{"requirements": "a"}')
    project_id, user_id, headers = member(mocked, signer)
    async with harness() as h:
        await h.redis.set(limit_key(user_id), CALL_TOKENS)
        _, events = await draft(h, project_id, headers)
        assert [e.event for e in events] == ["error"] and events[0].data["code"] == "quota-exceeded"
        assert len(llm.requests) == 1


# --- writer-1.1: prompt version and self-check (W15.1) --------------------------------------------------------------


async def test_writer_1_1_checks_its_draft_and_keeps_an_unchanged_one(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer
):
    # The check echoes the draft with other spacing and a trailing blank line: the same text.
    echo = DRAFT_EN.replace("\n* ", "\n*  ").replace(":\n", ":  \n") + "\n\n"
    llm.queue(sse_answer(*pieces_of(DRAFT_EN)), sse_answer(echo, tokens=(1000, 240)))
    project_id, user_id, headers = member(mocked, signer)
    async with harness() as h:
        _, events = await draft(h, project_id, headers, prompt="A library <for> members & staff")
        assert "reset" not in [e.event for e in events]
        done = events[-1].data
        assert done["text"] == DRAFT_EN and done["promptVersion"] == "writer-1.1"
        assert done["check"] == {"outcome": "unchanged", "reason": None}
        # Tokens of both calls behind the text.
        assert (done["tokensIn"], done["tokensOut"]) == (1900, 490)
        first, check = llm.requests
        assert "Write each function once" in first["messages"][0]["content"]
        assert check["model"] == "uml-writer" and check["reasoning_effort"] == "none"
        assert check["max_tokens"] == 1536 and "cache" not in check
        assert check["messages"][0]["content"].startswith("You check the requirements")
        user = check["messages"][1]["content"]
        assert user.startswith("<request>\nA library &lt;for&gt; members &amp; staff\n</request>\n<draft>\n")
        assert f"<draft>\n{DRAFT_EN}\n</draft>\n/no_think" in user
        assert [(e["step"], e["attempt"], e["outcome"], e["jobId"]) for e in usage(h)] == [
            ("draft", 0, "accepted", None),
            ("draft_check", 0, "accepted", None),
        ]
        assert usage(h)[1]["requestedModel"] == "uml-writer" and usage(h)[1]["model"] == WRITER_MODEL
        assert int(await h.redis.get(quota_key(user_id))) == 1150 + 1240


async def test_check_that_changes_the_text_resets_and_streams_the_corrected_text(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer
):
    llm.queue(sse_answer(*pieces_of(DRAFT_EN)), sse_answer(*pieces_of(CHECKED_EN, 300)))
    project_id, _, headers = member(mocked, signer)
    async with harness() as h:
        _, events = await draft(h, project_id, headers)
        names = [e.event for e in events]
        assert names.count("reset") == 1 and names[-1] == "done"
        reset = names.index("reset")
        assert events[reset].data == {"reason": "draft_check"}
        before = "".join(e.data["text"] for e in events[:reset])
        after = "".join(e.data["text"] for e in events[reset + 1 : -1])
        assert set(names[:reset]) == set(names[reset + 1 : -1]) == {"delta"}
        # The first draft streamed as it was written; the corrected text replaces it, line by line.
        assert (
            before.strip() == DRAFT_EN and after == CHECKED_EN and len(names) - reset - 2 == CHECKED_EN.count("\n") + 1
        )
        done = events[-1].data
        assert done["text"] == CHECKED_EN and done["words"] == word_count(CHECKED_EN)
        assert done["check"] == {"outcome": "changed", "reason": None}
        assert [(e["step"], e["outcome"]) for e in usage(h)] == [("draft", "accepted"), ("draft_check", "accepted")]


@pytest.mark.parametrize(
    ("answer", "code"),
    [
        ('{"requirements": "Member Workflow: ..."}', "output.json"),
        (f"Here is the corrected text:\n```json\n{json.dumps({'text': DRAFT_EN})}\n```", "output.json"),
        ("<think>\nThe draft looks fine.\n</think>", "output.empty"),
        ("The text has none of the three faults.", "output.short"),
        # Half of the draft: a summary, not a correction.
        ("\n".join(DRAFT_EN.splitlines()[:8]), "output.short"),
    ],
)
async def test_unusable_check_answer_keeps_the_first_draft(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer, answer: str, code: str
):
    llm.queue(sse_answer(*pieces_of(DRAFT_EN)), sse_answer(answer))
    project_id, _, headers = member(mocked, signer)
    async with harness() as h:
        _, events = await draft(h, project_id, headers)
        assert [e.event for e in events if e.event != "delta"] == ["done"]
        done = events[-1].data
        assert done["text"] == DRAFT_EN and done["check"] == {"outcome": "kept-first", "reason": code}
        assert len(llm.requests) == 2  # never asked again
        check = usage(h)[1]
        assert (check["step"], check["outcome"], check["errorCode"]) == ("draft_check", "rejected", code)


@pytest.mark.parametrize(
    ("failure", "reason", "status"),
    [
        (httpx.Response(500, json={"error": "boom"}), "model-error", "error"),
        (httpx.ReadTimeout("slow"), "model-timeout", "timeout"),
    ],
)
async def test_failed_check_call_keeps_the_first_draft(
    harness: HarnessFactory,
    mocked: FakeServices,
    llm: FakeLLM,
    signer: Signer,
    failure: httpx.Response | Exception,
    reason: str,
    status: str,
):
    llm.queue(sse_answer(*pieces_of(DRAFT_EN)), failure)
    project_id, user_id, headers = member(mocked, signer)
    async with harness() as h:
        _, events = await draft(h, project_id, headers)
        assert [e.event for e in events if e.event != "delta"] == ["done"]
        done = events[-1].data
        assert done["text"] == DRAFT_EN and done["check"] == {"outcome": "kept-first", "reason": reason}
        assert (done["tokensIn"], done["tokensOut"]) == (900, 250)
        check = usage(h)[1]
        assert (check["step"], check["status"], check["tokensIn"]) == ("draft_check", status, 0)
        assert int(await h.redis.get(quota_key(user_id))) == 1150


async def test_check_is_skipped_when_the_draft_used_up_the_quota(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer
):
    llm.queue(sse_answer(*pieces_of(DRAFT_EN)))
    project_id, user_id, headers = member(mocked, signer)
    async with harness() as h:
        await h.redis.set(limit_key(user_id), 1150)
        _, events = await draft(h, project_id, headers)
        done = events[-1].data
        assert done["text"] == DRAFT_EN and done["check"] == {"outcome": "kept-first", "reason": "quota-exceeded"}
        assert len(llm.requests) == 1 and [e["step"] for e in usage(h)] == ["draft"]


async def test_check_setting_off_makes_no_second_call(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer
):
    llm.queue(DRAFT_EN)
    project_id, _, headers = member(mocked, signer)
    async with harness(writer_check=False) as h:
        _, events = await draft(h, project_id, headers)
        assert events[-1].data["check"] is None and events[-1].data["promptVersion"] == "writer-1.1"
        assert len(llm.requests) == 1 and "Write each function once" in llm.requests[0]["messages"][0]["content"]
        assert [e["step"] for e in usage(h)] == ["draft"]


async def test_writer_1_0_is_served_byte_for_byte_and_never_checked(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer
):
    llm.queue(DRAFT_EN)
    project_id, _, headers = member(mocked, signer)
    answers = [{"questionId": "q1", "question": "Who uses it?", "answer": "Members"}]
    async with harness(writer_prompt="writer-1.0", writer_check=True) as h:
        _, events = await draft(h, project_id, headers, answers=answers)
        assert events[-1].data["promptVersion"] == "writer-1.0" and events[-1].data["check"] is None
        (sent,) = llm.requests
        expected = prompts.draft_messages(
            "Create a library system", "en", [prompts.QA("Who uses it?", "Members")], version="writer-1.0"
        )
        assert sent["messages"] == expected
        assert "Write each function once" not in sent["messages"][0]["content"]
        assert [e["step"] for e in usage(h)] == ["draft"]


# --- fine-tuned writer (W15.4) --------------------------------------------------------------------------------------

FT = {"writer_prompt": "writer-ft-1.0"}


async def test_writer_ft_drafts_on_its_own_alias_from_the_training_prompt_without_a_check(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer
):
    llm.queue(sse_answer(*pieces_of(DRAFT_EN), deployment=FT_MODEL))
    project_id, user_id, headers = member(mocked, signer)
    answers = [{"questionId": "q1", "question": "Who <uses> it?", "answer": "Members & staff"}]
    # AI_WRITER_CHECK stays on: the fine-tuned writer is served as trained, without writer-1.1's check.
    async with harness(**FT, writer_check=True) as h:
        _, events = await draft(h, project_id, headers, prompt="A library <for> members", answers=answers)
        assert [e.event for e in events if e.event != "delta"] == ["done"]
        assert "".join(e.data["text"] for e in events[:-1]) == DRAFT_EN
        done = events[-1].data
        assert (done["text"], done["promptVersion"], done["check"], done["model"]) == (
            DRAFT_EN,
            "writer-ft-1.0",
            None,
            FT_MODEL,
        )
        (sent,) = llm.requests
        assert sent["model"] == "uml-writer-ft" and sent["reasoning_effort"] == "none"
        assert sent["max_tokens"] == 896 and sent["temperature"] == 0
        expected = load_ft_prompt().render("A library <for> members", "en", [("Who <uses> it?", "Members & staff")])
        assert sent["messages"] == expected
        assert sent["messages"][1]["content"] == (
            "<request>\nA library &lt;for&gt; members\n</request>\n<answers>\nQuestion: Who &lt;uses&gt; it?\n"
            "Answer: Members &amp; staff\n</answers>\n/no_think"
        )
        (event,) = usage(h)
        assert (event["step"], event["attempt"], event["outcome"], event["jobId"]) == ("draft", 0, "accepted", None)
        assert (event["requestedModel"], event["model"]) == ("uml-writer-ft", FT_MODEL)
        assert int(await h.redis.get(quota_key(user_id))) == 1150


@pytest.mark.parametrize("answer", ['{"requirements": "Member Workflow: ..."}', "<think>\nHmm.\n</think>"])
async def test_writer_ft_refused_answer_is_not_asked_again(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer, answer: str
):
    llm.queue(answer)
    project_id, _, headers = member(mocked, signer)
    async with harness(**FT) as h:
        _, events = await draft(h, project_id, headers)
        assert [e.event for e in events] == ["error"]
        assert events[0].data == {
            "code": "invalid-output",
            "message": "the writer did not answer with a requirements text, in its one attempt",
        }
        assert len(llm.requests) == 1 and [e["outcome"] for e in usage(h)] == ["rejected"]


async def test_clarify_stays_on_the_base_writer_when_the_fine_tuned_one_drafts(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer
):
    llm.queue(json.dumps(QUESTIONS))
    project_id, _, headers = member(mocked, signer)
    async with harness(**FT) as h:
        response = await h.client.post("/ai/requirements/clarify", json=body(project_id), headers=headers)
        assert response.json() == QUESTIONS
        (sent,) = llm.requests
        assert sent["model"] == "uml-writer" and sent["messages"] == prompts.clarify_messages(
            "Create a library system", "en"
        )


async def test_start_up_refuses_an_altered_fine_tuned_prompt(harness: HarnessFactory, tmp_path: Path):
    altered = tmp_path / "writer_ft.json"
    altered.write_text(FT_PROMPT_FILE.read_text(encoding="utf-8").replace("plain text", "text"), encoding="utf-8")
    with pytest.raises(WriterFtPromptError, match="SHA-256"):
        async with harness(**FT, writer_ft_prompt_file=altered):
            pass
    # The other writers do not read the file at all.
    async with harness(writer_ft_prompt_file=altered) as h:
        assert h.settings.writer_prompt == "writer-1.1"


# --- shared checks --------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/ai/requirements/clarify", "/ai/requirements/draft"])
async def test_viewer_is_forbidden_and_no_model_is_called(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer, path: str
):
    project_id, _, headers = member(mocked, signer, role="viewer")
    async with harness() as h:
        response = await h.client.post(path, json=body(project_id), headers=headers)
        assert response.status_code == 403
        assert response.headers["content-type"].startswith("application/problem+json")
        assert response.json()["type"].endswith("/forbidden")
        assert llm.requests == [] and usage(h) == []


@pytest.mark.parametrize("path", ["/ai/requirements/clarify", "/ai/requirements/draft"])
async def test_quota_exceeded_is_429_before_any_model_call(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer, path: str
):
    project_id, user_id, headers = member(mocked, signer)
    async with harness() as h:
        await h.redis.set(quota_key(user_id), 10**9)
        response = await h.client.post(path, json=body(project_id), headers=headers)
        assert response.status_code == 429
        problem = response.json()
        assert problem["type"].endswith("/quota-exceeded") and problem["used"] == 10**9
        assert int(response.headers["Retry-After"]) > 0
        assert llm.requests == []


@pytest.mark.parametrize("path", ["/ai/requirements/clarify", "/ai/requirements/draft"])
async def test_owner_may_ask_and_unknown_project_is_not_found(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer, path: str
):
    llm.queue('{"questions": []}' if path.endswith("clarify") else DRAFT_EN)
    project_id, _, headers = member(mocked, signer, role="owner")
    async with harness(**DRAFT_ONLY) as h:
        assert (await h.client.post(path, json=body(project_id), headers=headers)).status_code == 200
        stranger, _ = new_ids()
        assert (await h.client.post(path, json=body(stranger), headers=headers)).status_code == 404


@pytest.mark.parametrize("path", ["/ai/requirements/clarify", "/ai/requirements/draft"])
@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"prompt": "   \n\t "}, "prompt"),
        ({"prompt": "x" * 8_001}, "prompt"),
        ({"language": "fr"}, "language"),
        ({"surprise": True}, "surprise"),
        ({"projectId": "not-a-uuid"}, "projectId"),
    ],
)
async def test_invalid_requests_are_400(
    harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer, path: str, change: dict, field: str
):
    project_id, _, headers = member(mocked, signer)
    async with harness() as h:
        response = await h.client.post(path, json={**body(project_id), **change}, headers=headers)
        assert response.status_code == 400, response.text
        assert response.json()["type"].endswith("/validation")
        assert field in {e["field"] for e in response.json()["errors"]}
        assert llm.requests == []


async def test_draft_answers_are_validated(harness: HarnessFactory, mocked: FakeServices, llm: FakeLLM, signer: Signer):
    project_id, _, headers = member(mocked, signer)
    async with harness() as h:
        too_many = [{"questionId": f"q{i}", "question": "Q?", "answer": "A"} for i in range(7)]
        blank_question = [{"questionId": "q1", "question": "  ", "answer": "A"}]
        extra = [{"questionId": "q1", "question": "Q?", "answer": "A", "id": "x"}]
        for answers, field in ((too_many, "answers"), (blank_question, "answers.0.question"), (extra, "answers.0.id")):
            response = await h.client.post(
                "/ai/requirements/draft", json=body(project_id, answers=answers), headers=headers
            )
            assert response.status_code == 400, answers
            assert field in {e["field"] for e in response.json()["errors"]}
        assert llm.requests == []


@pytest.mark.parametrize("path", ["/ai/requirements/clarify", "/ai/requirements/draft"])
async def test_without_a_token_is_401(harness: HarnessFactory, mocked: FakeServices, path: str):
    project_id, _ = new_ids()
    async with harness() as h:
        response = await h.client.post(path, json=body(project_id))
        assert response.status_code == 401 and response.headers["WWW-Authenticate"] == "Bearer"


async def test_endpoints_are_in_the_openapi_document(harness: HarnessFactory, mocked: FakeServices):
    async with harness() as h:
        paths = (await h.client.get("/openapi.json")).json()["paths"]
        assert "post" in paths["/ai/requirements/clarify"] and "post" in paths["/ai/requirements/draft"]


# --- a client that goes away ----------------------------------------------------------------------------------------


async def test_closing_the_draft_stream_cancels_the_model_call(mocked: FakeServices, llm: FakeLLM):
    cancelled = asyncio.Event()

    async def held_open() -> httpx.Response:
        try:
            await asyncio.Event().wait()  # the writer is still writing
        except asyncio.CancelledError:
            cancelled.set()
            raise
        raise AssertionError("unreachable")

    llm.queue(held_open)
    project_id, user_id = new_ids()
    async with httpx.AsyncClient() as http:
        quota = Quota(fakeredis.FakeAsyncRedis(), default_limit=10_000)

        def client(timeout_s: float) -> LiteLLMClient:
            return LiteLLMClient(
                http, base_url=LITELLM_URL, api_key="k", alias="uml-writer", timeout_s=timeout_s, max_tokens=100
            )

        writer = WriterService(
            projects=ProjectClient(http, base_url=PROJECT_URL, internal_token=INTERNAL_TOKEN),
            quota=quota,
            meter=Meter(quota, NoEvents(), Prices(0.3, 2.5)),
            clarify_llm=client(5),
            draft_llm=client(30),
            max_prompt_chars=8_000,
        )
        events = writer.stream_draft(DraftInput(user_id, project_id, "en", "A library", ()))
        # sse-starlette cancels the task reading the stream when the client disconnects.
        reader = asyncio.create_task(anext(events))
        await asyncio.wait_for(llm.started.wait(), timeout=5)
        reader.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await reader
        await asyncio.wait_for(cancelled.wait(), timeout=5)


async def test_closing_the_stream_during_the_check_cancels_the_check(mocked: FakeServices, llm: FakeLLM):
    checking, cancelled = asyncio.Event(), asyncio.Event()

    async def held_open() -> httpx.Response:
        checking.set()
        try:
            await asyncio.Event().wait()  # the writer is still checking
        except asyncio.CancelledError:
            cancelled.set()
            raise
        raise AssertionError("unreachable")

    llm.queue(sse_answer(*pieces_of(DRAFT_EN)), held_open)
    project_id, user_id = new_ids()
    events = RecordingEvents()
    async with httpx.AsyncClient() as http:
        quota = Quota(fakeredis.FakeAsyncRedis(), default_limit=10_000)
        writer = WriterService(
            projects=ProjectClient(http, base_url=PROJECT_URL, internal_token=INTERNAL_TOKEN),
            quota=quota,
            meter=Meter(quota, events, Prices(0.3, 2.5)),
            clarify_llm=LiteLLMClient(
                http, base_url=LITELLM_URL, api_key="k", alias="uml-writer", timeout_s=5, max_tokens=100
            ),
            draft_llm=LiteLLMClient(
                http, base_url=LITELLM_URL, api_key="k", alias="uml-writer", timeout_s=30, max_tokens=100
            ),
            max_prompt_chars=8_000,
        )
        stream = writer.stream_draft(DraftInput(user_id, project_id, "en", "A library", ()))
        shown: list[str] = []

        async def read() -> None:
            async for name, data in stream:
                shown.append(name)
                assert name == "delta", data

        reader = asyncio.create_task(read())
        await asyncio.wait_for(checking.wait(), timeout=5)
        reader.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await reader
        await asyncio.wait_for(cancelled.wait(), timeout=5)
        # The draft was shown and recorded; the cancelled check is neither finished nor recorded.
        assert shown and set(shown) == {"delta"}
        assert [e["step"] for e in events.of("usage.recorded")] == ["draft"]
