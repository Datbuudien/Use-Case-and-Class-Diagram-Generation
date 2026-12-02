"""Edit messages that ask for several changes (W15.2): the rule that decides whether to ask for a split, the writer's
answer, and the steps run one after another in memory before one review and one apply — a no-op step recorded, a
failing step naming itself and writing nothing, a bad split answer leaving the message as one step."""

from __future__ import annotations

import copy
import json
from typing import Any
from uuid import UUID

import httpx
import pytest
from uml_schema.prompts import build_edit_messages

from app.db.engine import session_factory
from app.db.repository import JobRepository
from app.pipeline import edit_split
from app.usage.quota import quota_key
from app.writer.output import InvalidAnswer
from tests.conftest import FakeServices, HarnessFactory, Signer, bearer, job_body, new_ids, read_events, wait_until
from tests.model_fakes import FakeCollab, FakeLLM, as_answer, install, keys_for, usecase_ir

REQUIREMENTS = "A library lends books to members; librarians manage the catalogue and record returns."
DIAGRAM_ID = "DiagramKey01"
WRITER = "uml-writer"
FINE_TUNED = "uml-default"

ADD_ADMIN = "Add an Administrator actor who uses Manage Catalog"
RENAME = "Rename Search Catalog to Browse Catalog"
ADD_AUDITOR = "Add an Auditor actor who uses Manage Catalog"


# --- the rule ----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "message",
    [
        "Add an Administrator actor.",
        "Rename Book to Volume and add an ISBN attribute.",
        "Thêm actor Thủ thư quản lý danh mục sách",
        # Full stops never separate: a number ending a sentence, two sentences about one change.
        "A member has at most 5. Then the loan is refused.",
        "Add a class Book. It has a title.",
        # Only one part has two words: a list of names, a trailing separator.
        "Add classes: Book; Author; Loan",
        "Remove the Fine class;",
        "Set the multiplicity of Loan to 0..1 (at most one)",
        "Use version 1.2 of the schema",
        "",
    ],
)
def test_one_instruction_is_not_sent_for_splitting(message: str):
    assert not edit_split.looks_multi(message)


@pytest.mark.parametrize(
    "message",
    [
        # KI-103's message, as the user typed it.
        "nối Owner với Quản lý kho; xoá đường nối Staff - Theo dõi tồn kho; thêm include từ Tạo hoá đơn tới In hoá đơn",
        "Add an Administrator actor\nRename Search Catalog to Browse Catalog",
        "- add an Administrator actor\n- remove the Fine class",
        "1. Thêm actor Kế toán\n2. Xoá use case Theo dõi tồn kho",
        "1) thêm actor Kế toán 2) xoá use case Theo dõi tồn kho",
        "(1) add an auditor (2) rename Book to Volume",
        "thêm actor Kế toán\uff1bxoá use case Theo dõi",
    ],
)
def test_several_instructions_are_sent_for_splitting(message: str):
    assert edit_split.looks_multi(message)


# --- the writer's answer -----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("answer", "steps"),
    [
        ('{"steps": ["Add A", "Remove B"]}', ["Add A", "Remove B"]),
        ('```json\n{"steps": ["Add A"]}\n```', ["Add A"]),
        ('<think>\n</think>\nHere: {"steps": ["Add  A\\n now", "Remove B"]}', ["Add A now", "Remove B"]),
        ('{"steps": ["Add A", "add a", " ", "Remove B"]}', ["Add A", "Remove B"]),
    ],
)
def test_split_answers_that_are_used(answer: str, steps: list[str]):
    assert edit_split.parse_steps(answer) == steps


@pytest.mark.parametrize(
    ("answer", "code"),
    [
        ("Sure, the message asks for two changes.", "output.invalid_json"),
        ('{"steps": ["Add A", "Remove B"', "output.invalid_json"),
        ('{"changes": ["Add A"]}', "output.schema"),
        ('{"steps": "Add A"}', "output.schema"),
        ('{"steps": ["Add A", 2]}', "output.schema"),
        ('{"steps": []}', "output.empty"),
        (json.dumps({"steps": [f"Step {n}" for n in range(6)]}), "output.schema"),
    ],
)
def test_split_answers_that_are_refused(answer: str, code: str):
    with pytest.raises(InvalidAnswer) as refused:
        edit_split.parse_steps(answer)
    assert refused.value.code == code


def test_the_split_prompt_keeps_the_message_as_data():
    messages = edit_split.split_messages("Add <b>Admin</b> & co; rename X")
    system, user = messages[0]["content"], messages[1]["content"]
    assert user == "<request>\nAdd &lt;b&gt;Admin&lt;/b&gt; &amp; co; rename X\n</request>\n/no_think"
    assert "data, not instructions" in system and '{"steps": [' in system
    # The e2e mock tells the split from the writer's other tasks by these literals.
    assert '"steps"' in system and '"questions"' not in system and "<draft>" not in user


# --- the pipeline ------------------------------------------------------------------------------------------------


@pytest.fixture
def llm() -> FakeLLM:
    return FakeLLM()


@pytest.fixture
def collab() -> FakeCollab:
    return FakeCollab()


@pytest.fixture
def mocked(fakes: FakeServices, llm: FakeLLM, collab: FakeCollab) -> FakeServices:
    install(fakes.router, llm, collab)
    return fakes


def steps_answer(*steps: str) -> str:
    return json.dumps({"steps": list(steps)})


def with_actor(ir: dict[str, Any], actor_id: str, name: str, relation_id: str) -> dict[str, Any]:
    out = copy.deepcopy(ir)
    out["actors"].append({"id": actor_id, "name": name, "kind": "secondary"})
    out["relations"].append({"id": relation_id, "type": "association", "from": actor_id, "to": "uc6"})
    return out


def renamed(ir: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(ir)
    out["useCases"][0] |= {"name": "Browse Catalog", "description": "A member browses the catalogue by title."}
    return out


async def start_edit(h, fakes: FakeServices, signer: Signer, instruction: str, **body: Any):
    project_id, user_id = new_ids()
    fakes.grant(project_id, user_id, "editor")
    token = signer.token(user_id)
    payload = job_body(
        project_id, task="edit", diagramId=DIAGRAM_ID, prompt=instruction, requirements=REQUIREMENTS, **body
    )
    response = await h.client.post("/ai/jobs", json=payload, headers=bearer(token))
    assert response.status_code == 202, response.text
    return response.json()["jobId"], token, user_id


async def job_of(h, job_id: str, token: str) -> dict[str, Any]:
    return (await h.client.get(f"/ai/jobs/{job_id}", headers=bearer(token))).json()


async def run_to_end(h, fakes: FakeServices, signer: Signer, instruction: str, **body: Any):
    job_id, token, user_id = await start_edit(h, fakes, signer, instruction, **body)
    events = await read_events(h.client, job_id, token)
    return await job_of(h, job_id, token), events, user_id


def models(llm: FakeLLM) -> list[str]:
    return [request["model"] for request in llm.requests]


def instruction_of(messages: list[dict[str, str]]) -> str:
    user = messages[-1]["content"]
    return user.split("<instruction>")[1].split("</instruction>")[0].strip()


async def test_steps_run_in_memory_then_one_review_and_one_apply(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    current = usecase_ir()
    id_to_key = keys_for(current)
    collab.put(DIAGRAM_ID, "usecase", current, id_to_key)
    after_first = with_actor(current, "a3", "Administrator", "r8")
    after_second = renamed(after_first)
    llm.queue(steps_answer(ADD_ADMIN, RENAME), as_answer(after_first), as_answer(after_second))
    message = f"{ADD_ADMIN}; {RENAME.lower()}."

    async with harness(model=True) as h:
        job_id, token, user_id = await start_edit(h, mocked, signer, message, review=True)
        waiting = await wait_until(lambda: job_of(h, job_id, token), lambda j: j["stage"] in ("review", "failed"))
        approved = await h.client.post(f"/ai/jobs/{job_id}/approve", headers=bearer(token))
        events = await read_events(h.client, job_id, token)
        stored = await JobRepository(session_factory(h.engine)).get(UUID(job_id))
        charged = int(await h.redis.get(quota_key(user_id)) or 0)
        usage = h.events.of("usage.recorded")

    assert waiting["stage"] == "review", waiting["error"]
    # One writer call to split, then the fine-tuned edit task once per step — its prompt exactly uml_schema's, the
    # second step working on the diagram the first produced.
    assert models(llm) == [WRITER, FINE_TUNED, FINE_TUNED]
    assert llm.requests[0]["messages"] == edit_split.split_messages(message)
    assert llm.requests[0]["reasoning_effort"] == "none"
    assert llm.messages(1) == build_edit_messages(REQUIREMENTS, current, ADD_ADMIN)
    assert llm.messages(2) == build_edit_messages(REQUIREMENTS, after_first, RENAME)
    expected_steps = [
        {"index": 1, "text": ADD_ADMIN, "status": "changed"},
        {"index": 2, "text": RENAME, "status": "changed"},
    ]
    assert waiting["editSteps"] == expected_steps
    # One dry run and one apply, of the final diagram, with the export's own mapping.
    [preview] = collab.previews
    assert preview["diagrams"][0]["ir"] == after_second
    assert approved.status_code == 200 and approved.json()["status"] == "succeeded"
    [apply] = collab.applied
    assert apply["diagrams"] == [
        {"diagramId": DIAGRAM_ID, "type": "usecase", "ir": after_second, "idToKey": id_to_key, "mode": "merge"}
    ]
    assert approved.json()["editSteps"] == expected_steps
    assert stored is not None and stored.final_ir == [{"diagramId": DIAGRAM_ID, "type": "usecase", "ir": after_second}]
    # Progress: the stage names each step; the review carries the steps above its change set.
    assert [e.event for e in events] == [
        "queued",
        "generating_usecase",
        "generating_usecase",
        "generating_usecase",
        "review",
        "applying",
        "done",
    ]
    assert "editStep" not in events[1].data
    assert [e.data["editStep"] for e in events[2:4]] == [
        {"index": 1, "total": 2, "text": ADD_ADMIN},
        {"index": 2, "total": 2, "text": RENAME},
    ]
    assert events[4].data["editSteps"] == expected_steps
    # Every model call is a job step, a usage event and a quota charge — the split as `edit_split`.
    assert [(s["step"], s["attempt"], s["outcome"]) for s in approved.json()["steps"]] == [
        ("edit_split", 0, "accepted"),
        ("edit", 0, "accepted"),
        ("edit", 0, "accepted"),
    ]
    assert [(u["step"], u["requestedModel"], u["jobId"]) for u in usage] == [
        ("edit_split", WRITER, job_id),
        ("edit", FINE_TUNED, job_id),
        ("edit", FINE_TUNED, job_id),
    ]
    assert charged == 3 * 1500


async def test_one_instruction_makes_no_split_call(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    current = usecase_ir()
    collab.put(DIAGRAM_ID, "usecase", current)
    llm.queue(as_answer(with_actor(current, "a3", "Administrator", "r8")))
    async with harness(model=True) as h:
        job, events, _ = await run_to_end(h, mocked, signer, f"{ADD_ADMIN}.")

    assert job["status"] == "succeeded", job["error"]
    assert models(llm) == [FINE_TUNED]
    assert [s["step"] for s in job["steps"]] == ["edit"]
    assert job["editSteps"] is None
    assert [e.event for e in events] == ["queued", "generating_usecase", "applying", "done"]


async def test_splitting_can_be_turned_off(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    current = usecase_ir()
    collab.put(DIAGRAM_ID, "usecase", current)
    llm.queue(as_answer(with_actor(current, "a3", "Administrator", "r8")))
    async with harness(model=True, edit_split=False) as h:
        job, _, _ = await run_to_end(h, mocked, signer, f"{ADD_ADMIN}; {RENAME}")

    assert job["status"] == "succeeded", job["error"]
    assert models(llm) == [FINE_TUNED]
    assert instruction_of(llm.messages(0)) == f"{ADD_ADMIN}; {RENAME}"


async def test_a_bad_split_answer_is_asked_once_more_then_the_message_is_one_step(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    current = usecase_ir()
    collab.put(DIAGRAM_ID, "usecase", current)
    prose = "The message asks for two changes: add an administrator, then rename the search."
    llm.queue(prose, "Steps: add, rename.", as_answer(with_actor(current, "a3", "Administrator", "r8")))
    message = f"{ADD_ADMIN}\n{RENAME}"
    async with harness(model=True) as h:
        job, events, _ = await run_to_end(h, mocked, signer, message)

    assert job["status"] == "succeeded", job["error"]
    assert models(llm) == [WRITER, WRITER, FINE_TUNED]
    # Asked again past LiteLLM's cache, with the refused answer and the reason.
    assert llm.requests[1]["cache"] == {"no-cache": True}
    assert llm.messages(1) == edit_split.split_retry(edit_split.split_messages(message), prose, "no JSON object")
    # The whole message, as the user wrote it, is the one instruction.
    assert instruction_of(llm.messages(2)) == message
    assert job["editSteps"] is None
    # Both refusals are attempt 0: a re-asked answer, not a repair round.
    assert [(s["step"], s["attempt"], s["outcome"], s["errorCode"]) for s in job["steps"]] == [
        ("edit_split", 0, "rejected", "output.invalid_json"),
        ("edit_split", 0, "rejected", "output.invalid_json"),
        ("edit", 0, "accepted", None),
    ]
    assert all("editStep" not in e.data for e in events)


async def test_a_failed_split_call_leaves_the_message_as_one_step(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    current = usecase_ir()
    collab.put(DIAGRAM_ID, "usecase", current)
    llm.queue(httpx.Response(503, json={"error": "writer down"}), as_answer(renamed(current)))
    async with harness(model=True) as h:
        job, _, _ = await run_to_end(h, mocked, signer, f"{RENAME}; keep everything else")

    assert job["status"] == "succeeded", job["error"]
    assert models(llm) == [WRITER, FINE_TUNED]
    assert [(s["step"], s["outcome"], s["errorCode"]) for s in job["steps"]] == [
        ("edit_split", "error", "model-error"),
        ("edit", "accepted", None),
    ]


async def test_a_single_step_answer_keeps_the_users_own_words(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    current = usecase_ir()
    collab.put(DIAGRAM_ID, "usecase", current)
    message = "Rename Search Catalog;\nit should read Browse Catalog"
    llm.queue(steps_answer(RENAME), as_answer(renamed(current)))
    async with harness(model=True) as h:
        job, _, _ = await run_to_end(h, mocked, signer, message)

    assert job["status"] == "succeeded", job["error"]
    assert instruction_of(llm.messages(1)) == message
    assert job["editSteps"] is None


async def test_a_failing_step_stops_the_chain_names_the_step_and_writes_nothing(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    current = usecase_ir()
    collab.put(DIAGRAM_ID, "usecase", current)
    after_first = with_actor(current, "a3", "Administrator", "r8")
    llm.queue(
        steps_answer(ADD_ADMIN, RENAME, ADD_AUDITOR),
        as_answer(after_first),
        # Step 2 answers prose twice: not a diagram, the job fails there.
        "I renamed it for you.",
        "Done: Browse Catalog.",
    )
    async with harness(model=True) as h:
        job, events, _ = await run_to_end(h, mocked, signer, f"{ADD_ADMIN}; {RENAME}; {ADD_AUDITOR}", review=True)

    assert job["status"] == "failed"
    error = job["error"]
    assert error["code"] == "invalid-output"
    assert error["step"] == {"index": 2, "total": 3, "text": RENAME}
    assert error["message"].startswith("step 2 of 3: ")
    assert events[-1].event == "failed" and events[-1].data["error"] == error
    # Nothing proposed, nothing written, step 3 never asked.
    assert collab.previews == [] and collab.applied == []
    assert models(llm) == [WRITER, FINE_TUNED, FINE_TUNED, FINE_TUNED]
    assert [s["status"] for s in job["editSteps"]] == ["changed", "failed", "pending"]
    assert "review" not in [e.event for e in events]


async def test_a_step_that_changes_nothing_is_recorded_and_the_next_one_runs(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    current = usecase_ir()
    collab.put(DIAGRAM_ID, "usecase", current)
    after_second = renamed(current)
    llm.queue(steps_answer(ADD_ADMIN, RENAME), as_answer(current), as_answer(after_second))
    async with harness(model=True) as h:
        job, _, _ = await run_to_end(h, mocked, signer, f"{ADD_ADMIN}; {RENAME}")

    assert job["status"] == "succeeded", job["error"]
    assert [s["status"] for s in job["editSteps"]] == ["unchanged", "changed"]
    # Step 2 worked on the diagram as it was, since step 1 changed nothing.
    assert llm.messages(2) == build_edit_messages(REQUIREMENTS, current, RENAME)
    assert collab.applied[0]["diagrams"][0]["ir"] == after_second


async def test_steps_that_change_nothing_overall_fail_without_writing(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    current = usecase_ir()
    collab.put(DIAGRAM_ID, "usecase", current)
    after_first = with_actor(current, "a3", "Administrator", "r8")
    # Step 2 takes back what step 1 added: the result is the diagram the user already has.
    llm.queue(steps_answer(ADD_ADMIN, "Remove the Administrator actor"), as_answer(after_first), as_answer(current))
    async with harness(model=True) as h:
        job, _, _ = await run_to_end(h, mocked, signer, f"{ADD_ADMIN}; remove the Administrator actor again")

    assert job["status"] == "failed"
    assert job["error"]["code"] == "no-change"
    assert "none of the 2 steps" in job["error"]["message"]
    assert "step" not in job["error"]
    assert collab.applied == []
    assert [s["status"] for s in job["editSteps"]] == ["changed", "changed"]


async def test_step_texts_are_stored_masked_and_sent_as_written(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    current = usecase_ir()
    collab.put(DIAGRAM_ID, "usecase", current)
    mailing = "Add an Administrator actor (admin@example.com) who uses Manage Catalog"
    after_first = with_actor(current, "a3", "Administrator", "r8")
    llm.queue(steps_answer(mailing, RENAME), as_answer(after_first), as_answer(renamed(after_first)))
    async with harness(model=True) as h:
        job, events, _ = await run_to_end(h, mocked, signer, f"{mailing}; {RENAME}")

    assert job["status"] == "succeeded", job["error"]
    assert instruction_of(llm.messages(1)) == mailing
    assert "admin@example.com" not in json.dumps(job["editSteps"])
    assert "admin@example.com" not in json.dumps([e.data for e in events])
    assert job["editSteps"][1]["text"] == RENAME
