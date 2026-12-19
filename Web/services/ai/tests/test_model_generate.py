"""Generate with the real pipeline against a mocked LiteLLM and collaboration service: prompts, strict acceptance,
repair, failures, fixes and the apply that follows."""

from __future__ import annotations

import asyncio
import copy
import json
from typing import Any
from uuid import UUID

import httpx
import pytest
from uml_schema import lint_usecase
from uml_schema.prompts import build_class_messages, build_repair_messages, build_usecase_messages

from app.db.engine import session_factory
from app.db.repository import JobRepository
from tests.conftest import FakeServices, HarnessFactory, Signer, bearer, job_body, new_ids, read_events, wait_until
from tests.model_fakes import (
    DEFAULT_CHANGE_SET,
    FALLBACK_MODEL,
    LOCAL_MODEL,
    FakeCollab,
    FakeLLM,
    as_answer,
    class_ir,
    install,
    usecase_ir,
)

EMPTY_USECASE = {
    "schemaVersion": "1.2",
    "system": {"name": "System"},
    "actors": [],
    "useCases": [],
    "relations": [],
    "constraints": [],
}
EMPTY_CLASS = {"schemaVersion": "1.2", "classes": [], "relations": [], "constraints": []}

PROMPT = "A library lends books to members; librarians manage the catalogue and record returns."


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


async def run(h, fakes: FakeServices, signer: Signer, **body: Any) -> tuple[dict[str, Any], list[Any], str]:
    project_id, user_id = new_ids()
    fakes.grant(project_id, user_id, "editor")
    token = signer.token(user_id)
    response = await h.client.post("/ai/jobs", json=job_body(project_id, prompt=PROMPT, **body), headers=bearer(token))
    assert response.status_code == 202, response.text
    job_id = response.json()["jobId"]
    events = await read_events(h.client, job_id, token)
    job = (await h.client.get(f"/ai/jobs/{job_id}", headers=bearer(token))).json()
    return job, events, token


def stages(events) -> list[str]:
    return [e.event for e in events]


async def test_two_step_generate_applies_both_diagrams(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    uc, cl = usecase_ir(), class_ir()
    llm.queue(as_answer(uc), as_answer(cl))
    async with harness(model=True) as h:
        job, events, _ = await run(h, mocked, signer)
        stored = await JobRepository(session_factory(h.engine)).get(UUID(job["id"]))

    assert job["status"] == "succeeded", job["error"]
    assert stages(events) == ["queued", "generating_usecase", "generating_class", "applying", "done"]
    # Prompts come only from uml_schema, the class step with the accepted use case diagram in context.
    assert llm.messages(0) == build_usecase_messages(PROMPT)
    assert llm.messages(1) == build_class_messages(PROMPT, uc)
    first = llm.requests[0]
    assert first["model"] == "uml-default"
    assert first["temperature"] == 0
    assert first["reasoning_effort"] == "none"
    assert "cache" not in first
    assert "response_format" not in first
    # One apply with both diagrams, replacing what is there.
    [apply] = collab.applied
    assert apply["jobId"] == job["id"]
    assert apply["diagrams"] == [
        {"type": "usecase", "ir": uc, "mode": "replace"},
        {"type": "class", "ir": cl, "mode": "replace"},
    ]
    # The change set and snapshot come from the collaboration service and are passed on untouched.
    assert job["changeSet"] == DEFAULT_CHANGE_SET
    assert events[-1].data["changeSet"] == DEFAULT_CHANGE_SET
    assert job["snapshotId"] == collab.snapshot_id
    assert events[-1].data["snapshotId"] == collab.snapshot_id
    steps = [(s["step"], s["attempt"], s["outcome"], s["requestedModel"], s["model"]) for s in job["steps"]]
    assert steps == [
        ("usecase", 0, "accepted", "uml-default", LOCAL_MODEL),
        ("class", 0, "accepted", "uml-default", LOCAL_MODEL),
    ]
    # The diagrams as applied are kept for the analysis export, under the ids collab wrote them to; never returned.
    assert stored is not None
    assert stored.final_ir == [
        {"diagramId": "Newusecase", "type": "usecase", "ir": uc},
        {"diagramId": "Newclass", "type": "class", "ir": cl},
    ]
    assert "finalIr" not in job and "finalIr" not in events[-1].data
    assert job["steps"][0]["tokensIn"] == 1200
    assert job["steps"][0]["tokensOut"] == 300


async def test_fallback_model_is_recorded(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    llm.model, llm.fallback = FALLBACK_MODEL, True
    llm.queue(as_answer(usecase_ir()))
    async with harness(model=True) as h:
        job, _, _ = await run(h, mocked, signer, targets=["usecase"])
    [step] = job["steps"]
    assert step["requestedModel"] == "uml-default"
    assert step["model"] == FALLBACK_MODEL
    assert step["fallback"] is True


REJECTED = [
    pytest.param(lambda d: f"```json\n{d}\n```", "output.prose", id="code-fence"),
    pytest.param(lambda d: f"Here is the diagram:\n{d}", "output.prose", id="prose-before"),
    pytest.param(lambda d: f"{d}\nI added two actors.", "output.prose", id="prose-after"),
    pytest.param(lambda d: f" {d}", "output.prose", id="leading-space"),
    pytest.param(lambda d: d[:-40], "output.prose", id="truncated"),
    pytest.param(lambda d: d[:-1] + ",}", "output.invalid_json", id="broken-json"),
    pytest.param(lambda d: f"[{d}]", "output.prose", id="array"),
    pytest.param(lambda d: "", "output.empty", id="empty"),
    pytest.param(
        lambda d: json.dumps({"summary": "Added a librarian", "diagram": json.loads(d)}),
        "output.forbidden_field",
        id="summary-envelope",
    ),
    pytest.param(
        lambda d: json.dumps({"actions": [{"op": "add", "element": "a3"}]}), "output.forbidden_field", id="actions"
    ),
    pytest.param(
        lambda d: json.dumps({**json.loads(d), "changeLog": ["renamed uc1"]}), "output.forbidden_field", id="changelog"
    ),
    pytest.param(
        lambda d: json.dumps({**json.loads(d), "layout": {"a1": {"x": 0, "y": 0}}}),
        "output.forbidden_field",
        id="layout",
    ),
]


@pytest.mark.parametrize(("make", "code"), REJECTED)
async def test_answers_that_are_not_one_diagram_object_are_rejected(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab, make, code
):
    bad = make(as_answer(usecase_ir()))
    llm.queue(bad, bad)
    async with harness(model=True) as h:
        job, events, _ = await run(h, mocked, signer, targets=["usecase"])

    assert job["status"] == "failed"
    assert job["error"]["code"] == "invalid-output"
    assert code in job["error"]["message"]
    assert events[-1].event == "failed"
    # Asked once more, past LiteLLM's response cache; then given up. Nothing is extracted, nothing applied.
    assert len(llm.requests) == 2
    assert "cache" not in llm.requests[0]
    assert llm.requests[1]["cache"] == {"no-cache": True}
    assert llm.requests[1]["messages"] == llm.requests[0]["messages"]
    assert [(s["outcome"], s["errorCode"]) for s in job["steps"]] == [("rejected", code), ("rejected", code)]
    assert collab.applied == []


async def test_rejected_answer_retried_past_the_cache_can_succeed(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    uc = usecase_ir()
    llm.queue(f"```json\n{as_answer(uc)}\n```", as_answer(uc))
    async with harness(model=True) as h:
        job, _, _ = await run(h, mocked, signer, targets=["usecase"])
    assert job["status"] == "succeeded"
    assert [s["outcome"] for s in job["steps"]] == ["rejected", "accepted"]
    assert collab.applied[0]["diagrams"][0]["ir"] == uc


def _orphaned_usecase() -> dict[str, Any]:
    """Lint-invalid but schema-valid: Search Catalog loses its only association."""

    broken = usecase_ir()
    broken["relations"] = [r for r in broken["relations"] if r["id"] != "r1"]
    return broken


async def test_lint_errors_are_repaired_with_uml_schema_messages(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    broken, fixed = _orphaned_usecase(), usecase_ir()
    errors = lint_usecase(broken)
    assert errors, "the fixture must fail lint"
    llm.queue(as_answer(broken), as_answer(fixed))
    async with harness(model=True) as h:
        job, events, _ = await run(h, mocked, signer, targets=["usecase"])

    assert job["status"] == "succeeded"
    assert stages(events) == ["queued", "generating_usecase", "repairing", "applying", "done"]
    repairing = events[2].data
    assert repairing["step"] == "usecase"
    assert repairing["attempt"] == 1
    assert repairing["lintErrors"] == errors
    # The repair prompt is uml_schema's, fed the complete error array the linter produced.
    assert llm.messages(1) == build_repair_messages(PROMPT, broken, errors)
    assert [(s["attempt"], s["outcome"], s["lintErrors"]) for s in job["steps"]] == [
        (0, "repair", errors),
        (1, "accepted", []),
    ]
    assert collab.applied[0]["diagrams"][0]["ir"] == fixed


async def test_schema_errors_reach_repair_in_uml_schema_lint_format(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    broken = usecase_ir()
    broken["actors"][0]["kind"] = "main"
    llm.queue(as_answer(broken), as_answer(usecase_ir()))
    async with harness(model=True) as h:
        job, _, _ = await run(h, mocked, signer, targets=["usecase"])
    [first, _] = job["steps"]
    assert first["outcome"] == "repair"
    assert first["lintErrors"] == lint_usecase(broken)
    assert first["lintErrors"][0]["code"] == "schema"
    assert first["lintErrors"][0]["path"] == "usecase.actors[0].kind"
    assert job["status"] == "succeeded"


def _extend_without_condition(take: int) -> dict[str, Any]:
    """Lint-invalid with a hard error (extend-condition), different on every take so repair never sees a repeat."""

    broken = usecase_ir()
    extend = next(r for r in broken["relations"] if r["type"] == "extend")
    del extend["condition"]
    next(u for u in broken["useCases"] if u["id"] == "uc5")["description"] = f"A member pays a late fee ({take})."
    return broken


async def test_repair_rounds_exhausted(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    answers = [_extend_without_condition(take) for take in range(3)]
    llm.queue(*(as_answer(a) for a in answers))
    async with harness(model=True) as h:
        job, events, _ = await run(h, mocked, signer, targets=["usecase"])

    assert stages(events) == ["queued", "generating_usecase", "repairing", "repairing", "failed"]
    assert len(llm.requests) == 3
    error = job["error"]
    assert error["code"] == "lint-unrecoverable"
    assert error["lintErrors"] == lint_usecase(answers[-1])
    assert [s["attempt"] for s in job["steps"]] == [0, 1, 2]
    assert collab.applied == []


async def test_generate_with_only_mild_errors_left_is_applied_with_warnings(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    orphaned = _orphaned_usecase()
    # The repair gives back the same diagram: repair stops there instead of spending the second round.
    llm.queue(as_answer(orphaned), as_answer(orphaned))
    async with harness(model=True) as h:
        job, events, _ = await run(h, mocked, signer, targets=["usecase"])

    assert job["status"] == "succeeded", job["error"]
    assert stages(events) == ["queued", "generating_usecase", "repairing", "applying", "done"]
    assert len(llm.requests) == 2
    assert job["warnings"] == lint_usecase(orphaned)
    [diagram] = collab.applied[0]["diagrams"]
    assert (diagram["mode"], diagram["acceptedLint"]) == ("replace", ["orphan-usecase"])


async def test_repair_can_be_turned_off(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    llm.queue(as_answer(_extend_without_condition(0)))
    async with harness(model=True, max_repair_rounds=0) as h:
        job, _, _ = await run(h, mocked, signer, targets=["usecase"])
    assert job["error"]["code"] == "lint-unrecoverable"
    assert len(llm.requests) == 1


async def test_model_timeout(harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM):
    llm.queue(httpx.ReadTimeout("read timed out"))
    async with harness(model=True) as h:
        job, events, _ = await run(h, mocked, signer)
    assert events[-1].event == "failed"
    assert job["error"]["code"] == "model-timeout"
    [step] = job["steps"]
    assert (step["outcome"], step["errorCode"], step["requestedModel"]) == ("timeout", "timeout", "uml-default")


async def test_model_service_error(harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM):
    # LiteLLM's answer once both the local model and the fallback failed.
    llm.queue(httpx.Response(500, json={"error": {"message": "fallback failed; the prompt was: ..."}}))
    async with harness(model=True) as h:
        job, _, _ = await run(h, mocked, signer)
    assert job["error"] == {"code": "model-error", "message": "the model service answered 500", "lintErrors": None}
    assert job["steps"][0]["outcome"] == "error"


async def test_too_large_diagram_is_refused(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    big = usecase_ir()
    for n in range(7, 22):
        big["useCases"].append({"id": f"uc{n}", "name": f"Use Case {n}", "description": "d"})
    llm.queue(as_answer(big))
    async with harness(model=True) as h:
        job, _, _ = await run(h, mocked, signer, targets=["usecase"])
    assert job["error"]["code"] == "too-large"
    assert job["steps"][0]["outcome"] == "too-large"
    assert collab.applied == []


async def test_enum_dependency_and_generated_ids_are_fixed(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    expected = class_ir()
    answer = copy.deepcopy(expected)
    # Loan has a LoanStatus attribute; the model forgot the dependency, and wrote a constraint id by hand.
    answer["relations"] = [r for r in answer["relations"] if r["id"] != "e5"]
    answer["constraints"][0]["id"] = "con1"
    collab.put("UcDiagram001", "usecase", usecase_ir())
    llm.queue(as_answer(answer))
    async with harness(model=True) as h:
        job, _, _ = await run(h, mocked, signer, targets=["class"])

    assert job["status"] == "succeeded", job["error"]
    applied = collab.applied[0]["diagrams"][0]["ir"]
    assert {"id": "e5", "type": "dependency", "from": "c4", "to": "c6"} in applied["relations"]
    [step] = [s for s in job["steps"] if s["step"] == "class"]
    assert "enum-dependency:add:e5:c4->c6" in step["fixes"]
    assert any(f.startswith("id:constraints[0].id:con1->") for f in step["fixes"])


async def test_class_only_uses_the_projects_use_case_diagram(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    uc = usecase_ir()
    collab.put("UcDiagram001", "usecase", uc)
    collab.put("ClDiagram001", "class", EMPTY_CLASS)
    llm.queue(as_answer(class_ir()))
    async with harness(model=True) as h:
        job, events, _ = await run(h, mocked, signer, targets=["class"], diagramId="ClDiagram001")
    assert job["status"] == "succeeded"
    assert stages(events) == ["queued", "generating_class", "applying", "done"]
    assert llm.messages(0) == build_class_messages(PROMPT, uc)
    assert collab.applied[0]["diagrams"] == [
        {"diagramId": "ClDiagram001", "type": "class", "ir": class_ir(), "mode": "replace"}
    ]


async def test_class_only_without_use_case_diagram_generates_one_for_context(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    llm.queue(as_answer(usecase_ir()), as_answer(class_ir()))
    async with harness(model=True) as h:
        job, events, _ = await run(h, mocked, signer, targets=["class"])
    assert stages(events) == ["queued", "generating_usecase", "generating_class", "applying", "done"]
    # Only the class diagram is written; the use case diagram was context.
    assert [d["type"] for d in collab.applied[0]["diagrams"]] == ["class"]
    assert job["status"] == "succeeded"


async def test_class_only_with_an_empty_use_case_diagram_generates_one_for_context(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    """A new project has an empty use case tab: lint-clean, but no context the model can work from."""

    empty = {**usecase_ir(), "actors": [], "useCases": [], "relations": [], "constraints": []}
    collab.put("UcDiagram001", "usecase", empty)
    uc = usecase_ir()
    llm.queue(as_answer(uc), as_answer(class_ir()))
    async with harness(model=True) as h:
        job, events, _ = await run(h, mocked, signer, targets=["class"])
    assert job["status"] == "succeeded"
    assert stages(events) == ["queued", "generating_usecase", "generating_class", "applying", "done"]
    assert llm.messages(1) == build_class_messages(PROMPT, uc)
    # The user's empty tab stays as it is.
    assert [d["type"] for d in collab.applied[0]["diagrams"]] == ["class"]


async def test_apply_refused_by_collab_lint(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    collab.apply_status = 422
    collab.apply_refusal = {
        "code": "invalid-ir",
        "message": "the IR does not pass lint",
        "issues": [{"code": "missing-endpoint", "path": "diagrams[0].usecase.relations[0].to"}],
    }
    llm.queue(as_answer(usecase_ir()))
    async with harness(model=True) as h:
        job, events, _ = await run(h, mocked, signer, targets=["usecase"])
    assert events[-1].event == "failed"
    assert job["error"] == {
        "code": "apply-failed",
        "message": "the IR does not pass lint",
        "lintErrors": collab.apply_refusal["issues"],
    }
    assert job["snapshotId"] is None
    assert job["changeSet"] is None


async def test_cancel_while_the_model_is_working(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    never = asyncio.Event()

    async def hang():
        await never.wait()

    llm.queue(hang)
    project_id, user_id = new_ids()
    mocked.grant(project_id, user_id, "editor")
    token = signer.token(user_id)
    async with harness(model=True) as h:
        job_id = (await h.client.post("/ai/jobs", json=job_body(project_id), headers=bearer(token))).json()["jobId"]
        await asyncio.wait_for(llm.started.wait(), 5)
        cancelled = await h.client.delete(f"/ai/jobs/{job_id}", headers=bearer(token))
        events = await read_events(h.client, job_id, token)
        await asyncio.sleep(0.1)
        job = (await h.client.get(f"/ai/jobs/{job_id}", headers=bearer(token))).json()
    assert cancelled.status_code == 200
    assert stages(events) == ["queued", "generating_usecase", "cancelled"]
    assert job["status"] == "cancelled"
    assert collab.applied == []


async def test_cannot_cancel_once_applying(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    collab.hold_apply = asyncio.Event()
    llm.queue(as_answer(usecase_ir()))
    project_id, user_id = new_ids()
    mocked.grant(project_id, user_id, "editor")
    token = signer.token(user_id)
    async with harness(model=True) as h:
        body = job_body(project_id, targets=["usecase"])
        job_id = (await h.client.post("/ai/jobs", json=body, headers=bearer(token))).json()["jobId"]
        await asyncio.wait_for(collab.apply_started.wait(), 5)
        refused = await h.client.delete(f"/ai/jobs/{job_id}", headers=bearer(token))
        collab.hold_apply.set()
        events = await read_events(h.client, job_id, token)

        async def job():
            return (await h.client.get(f"/ai/jobs/{job_id}", headers=bearer(token))).json()

        final = await wait_until(job, lambda j: j["status"] != "running")
    assert refused.status_code == 409
    assert refused.json()["type"].endswith("/job-applying")
    assert events[-1].event == "done"
    assert final["status"] == "succeeded"
    assert UUID(final["snapshotId"])


async def test_generate_into_new_tabs(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    # The editor creates the empty tabs before it asks.
    collab.put("NewUcTab0001", "usecase", EMPTY_USECASE)
    collab.put("NewClTab0001", "class", EMPTY_CLASS)
    llm.queue(as_answer(usecase_ir()), as_answer(class_ir()))
    async with harness(model=True) as h:
        job, _, _ = await run(h, mocked, signer, diagramIds={"usecase": "NewUcTab0001", "class": "NewClTab0001"})
    assert job["status"] == "succeeded"
    assert job["diagramIds"] == {"usecase": "NewUcTab0001", "class": "NewClTab0001"}
    assert [(d["diagramId"], d["type"]) for d in collab.applied[0]["diagrams"]] == [
        ("NewUcTab0001", "usecase"),
        ("NewClTab0001", "class"),
    ]


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"diagramIds": {"class": "A"}, "targets": ["usecase"]}, id="kind-not-targeted"),
        pytest.param({"diagramIds": {"usecase": "A", "class": "A"}}, id="same-diagram-twice"),
        pytest.param({"diagramIds": {"usecase": "A"}, "diagramId": "B", "targets": ["usecase"]}, id="both-forms"),
        pytest.param({"diagramIds": {"usecase": "../x"}}, id="bad-id"),
        pytest.param({"diagramIds": {"sequence": "A"}}, id="bad-kind"),
        pytest.param({"task": "edit", "diagramId": "A", "diagramIds": {"usecase": "B"}}, id="edit"),
    ],
)
async def test_diagram_ids_validation(harness: HarnessFactory, mocked: FakeServices, signer: Signer, body):
    project_id, user_id = new_ids()
    mocked.grant(project_id, user_id, "editor")
    async with harness(model=True) as h:
        response = await h.client.post(
            "/ai/jobs", json=job_body(project_id, **body), headers=bearer(signer.token(user_id))
        )
    assert response.status_code == 400, response.text


async def test_named_diagrams_must_exist_and_be_of_their_kind(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    collab.put("UcTab", "usecase", usecase_ir())
    collab.put("OtherUcTab", "usecase", usecase_ir())
    async with harness(model=True) as h:
        wrong, _, _ = await run(h, mocked, signer, diagramIds={"usecase": "UcTab", "class": "OtherUcTab"})
        missing, _, _ = await run(h, mocked, signer, diagramIds={"usecase": "UcTab", "class": "Gone"})
    assert wrong["error"]["code"] == "wrong-diagram-type"
    assert missing["error"]["code"] == "diagram-not-found"
    # Refused before any model call and before anything was written.
    assert llm.requests == []
    assert collab.applied == []
