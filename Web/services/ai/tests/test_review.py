"""Review before apply: a job asked with `review` stops after the model work with the change set an apply would make,
and writes only when approved — all of it or some of its diagrams. Discarding is cancelling; nobody deciding in time
discards it; a restart keeps it."""

from __future__ import annotations

import asyncio
from typing import Any
from uuid import UUID, uuid4

import pytest

from app.pipeline.stub import StubPipeline, stub_changes
from tests.conftest import FakeServices, HarnessFactory, Signer, bearer, job_body, new_ids, read_events, wait_until
from tests.model_fakes import DEFAULT_CHANGE_SET, FakeCollab, FakeLLM, as_answer, class_ir, install, usecase_ir


async def start(h, fakes: FakeServices, signer: Signer, **body: Any) -> tuple[str, dict[str, str], UUID]:
    project_id, user_id = new_ids()
    fakes.grant(project_id, user_id, "editor")
    headers = bearer(signer.token(user_id))
    response = await h.client.post("/ai/jobs", json=job_body(project_id, review=True, **body), headers=headers)
    assert response.status_code == 202, response.text
    return response.json()["jobId"], headers, project_id


async def job_of(h, job_id: str, headers: dict[str, str]) -> dict[str, Any]:
    return (await h.client.get(f"/ai/jobs/{job_id}", headers=headers)).json()


async def in_review(h, job_id: str, headers: dict[str, str]) -> dict[str, Any]:
    return await wait_until(lambda: job_of(h, job_id, headers), lambda j: j["stage"] in ("review", "failed"))


# --- the flow, with the stub pipeline --------------------------------------------------------------------------------


async def test_a_reviewed_job_waits_with_its_proposal_and_writes_on_approval(
    harness: HarnessFactory, fakes: FakeServices, signer: Signer
):
    async with harness() as h:
        job_id, headers, project_id = await start(h, fakes, signer)
        waiting = await in_review(h, job_id, headers)
        # Holding the project: no second job meanwhile.
        second = await h.client.post("/ai/jobs", json=job_body(project_id), headers=headers)
        approved = await h.client.post(f"/ai/jobs/{job_id}/approve", headers=headers)
        events = await read_events(h.client, job_id, headers["Authorization"].split()[1])

    assert waiting["status"] == "running" and waiting["review"] is True
    assert waiting["proposal"]["changeSet"] == stub_changes(["usecase", "class"])
    assert waiting["proposal"]["diagrams"] == [
        {"type": "usecase", "diagramId": "stub-usecase"},
        {"type": "class", "diagramId": "stub-class"},
    ]
    assert waiting["proposal"]["expiresAt"]
    assert second.status_code == 409
    assert approved.status_code == 200
    assert approved.json()["status"] == "succeeded" and approved.json()["proposal"] is None
    assert approved.json()["changeSet"] == stub_changes(["usecase", "class"])
    assert [e.event for e in events] == [
        "queued",
        "generating_usecase",
        "generating_class",
        "review",
        "applying",
        "done",
    ]
    review = next(e for e in events if e.event == "review")
    assert review.data["changeSet"] == stub_changes(["usecase", "class"])
    assert review.data["diagrams"][0]["type"] == "usecase"
    assert h.events.types()[-1] == "ai.job.succeeded"


async def test_only_the_diagrams_approved_are_written(harness: HarnessFactory, fakes: FakeServices, signer: Signer):
    async with harness() as h:
        job_id, headers, _ = await start(h, fakes, signer)
        await in_review(h, job_id, headers)
        approved = await h.client.post(f"/ai/jobs/{job_id}/approve", json={"diagrams": ["class"]}, headers=headers)

    assert approved.status_code == 200
    assert approved.json()["changeSet"] == stub_changes(["class"])


async def test_approval_happens_once_and_only_in_review(harness: HarnessFactory, fakes: FakeServices, signer: Signer):
    async with harness() as h:
        job_id, headers, _ = await start(h, fakes, signer)
        await in_review(h, job_id, headers)
        first = await h.client.post(f"/ai/jobs/{job_id}/approve", headers=headers)
        again = await h.client.post(f"/ai/jobs/{job_id}/approve", headers=headers)
        # A job not asked with review never waits for one.
        project_id, user_id = new_ids()
        fakes.grant(project_id, user_id, "editor")
        other_headers = bearer(signer.token(user_id))
        direct = (await h.client.post("/ai/jobs", json=job_body(project_id), headers=other_headers)).json()["jobId"]
        await wait_until(lambda: job_of(h, direct, other_headers), lambda j: j["status"] == "succeeded")
        not_reviewed = await h.client.post(f"/ai/jobs/{direct}/approve", headers=other_headers)

    assert first.status_code == 200
    assert again.status_code == 409 and again.json()["type"].endswith("/job-not-in-review")
    assert not_reviewed.status_code == 409


async def test_two_approvals_at_once_write_once(harness: HarnessFactory, fakes: FakeServices, signer: Signer):
    async with harness(pipeline=StubPipeline(delay_s=0.05)) as h:
        job_id, headers, _ = await start(h, fakes, signer)
        await in_review(h, job_id, headers)
        both = await asyncio.gather(
            h.client.post(f"/ai/jobs/{job_id}/approve", headers=headers),
            h.client.post(f"/ai/jobs/{job_id}/approve", headers=headers),
        )

    assert sorted(r.status_code for r in both) == [200, 409]
    assert h.events.types().count("ai.job.succeeded") == 1


async def test_a_proposal_is_discarded_like_a_job_is_cancelled(
    harness: HarnessFactory, fakes: FakeServices, signer: Signer
):
    async with harness() as h:
        job_id, headers, project_id = await start(h, fakes, signer)
        await in_review(h, job_id, headers)
        discarded = await h.client.delete(f"/ai/jobs/{job_id}", headers=headers)
        approved = await h.client.post(f"/ai/jobs/{job_id}/approve", headers=headers)
        events = await read_events(h.client, job_id, headers["Authorization"].split()[1])
        next_job = await h.client.post("/ai/jobs", json=job_body(project_id), headers=headers)

    assert discarded.status_code == 200 and discarded.json()["status"] == "cancelled"
    assert approved.status_code == 409
    assert [e.event for e in events][-2:] == ["review", "cancelled"]
    assert "ai.job.cancelled" in h.events.types()
    assert next_job.status_code == 202


async def test_diagrams_outside_the_proposal_are_refused(harness: HarnessFactory, fakes: FakeServices, signer: Signer):
    async with harness() as h:
        job_id, headers, _ = await start(h, fakes, signer, targets=["usecase"])
        await in_review(h, job_id, headers)
        outside = await h.client.post(f"/ai/jobs/{job_id}/approve", json={"diagrams": ["class"]}, headers=headers)
        invalid = await h.client.post(f"/ai/jobs/{job_id}/approve", json={"diagrams": []}, headers=headers)
        still = await job_of(h, job_id, headers)

    assert outside.status_code == 400 and outside.json()["type"].endswith("/validation")
    assert invalid.status_code == 400
    assert still["stage"] == "review"


async def test_somebody_elses_proposal_is_not_found(harness: HarnessFactory, fakes: FakeServices, signer: Signer):
    async with harness() as h:
        job_id, headers, _ = await start(h, fakes, signer)
        await in_review(h, job_id, headers)
        stranger = await h.client.post(f"/ai/jobs/{job_id}/approve", headers=bearer(signer.token(uuid4())))

    assert stranger.status_code == 404


async def test_nobody_deciding_in_time_discards_the_proposal(
    harness: HarnessFactory, fakes: FakeServices, signer: Signer
):
    async with harness(review_ttl_s=0.2, review_sweep_s=0.05) as h:
        job_id, headers, _ = await start(h, fakes, signer)
        await in_review(h, job_id, headers)
        expired = await wait_until(lambda: job_of(h, job_id, headers), lambda j: j["status"] == "cancelled", 3)

    assert expired["error"]["code"] == "review-expired"


async def test_a_restart_keeps_the_proposal_and_it_can_still_be_approved(
    harness: HarnessFactory, fakes: FakeServices, signer: Signer
):
    async with harness() as h:
        job_id, headers, _ = await start(h, fakes, signer)
        await in_review(h, job_id, headers)
    async with harness() as h:
        kept = await job_of(h, job_id, headers)
        # No live channel any more: the stream tells the stored state, the proposal included.
        events = await read_events(h.client, job_id, headers["Authorization"].split()[1])
        approved = await h.client.post(f"/ai/jobs/{job_id}/approve", headers=headers)

    assert kept["status"] == "running" and kept["stage"] == "review"
    assert [e.event for e in events] == ["review"]
    assert events[0].data["changeSet"] == stub_changes(["usecase", "class"])
    assert approved.json()["status"] == "succeeded"


# --- with the model pipeline: the dry run, then the apply of exactly what was approved -----------------------------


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


async def test_the_model_pipeline_previews_then_applies_what_was_approved(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    uc, cl = usecase_ir(), class_ir()
    llm.queue(as_answer(uc), as_answer(cl))
    async with harness(model=True) as h:
        job_id, headers, _ = await start(h, mocked, signer)
        waiting = await in_review(h, job_id, headers)
        applied_before = list(collab.applied)
        approved = await h.client.post(f"/ai/jobs/{job_id}/approve", json={"diagrams": ["usecase"]}, headers=headers)

    assert waiting["proposal"]["changeSet"] == DEFAULT_CHANGE_SET
    [preview] = collab.previews
    assert [d["type"] for d in preview["diagrams"]] == ["usecase", "class"]
    assert applied_before == []
    assert approved.json()["status"] == "succeeded"
    [apply] = collab.applied
    assert apply["diagrams"] == [{"type": "usecase", "ir": uc, "mode": "replace"}]


async def test_a_refused_preview_fails_the_job_before_review(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    collab.apply_status = 422
    collab.apply_refusal = {"code": "ir-rejected", "message": "lint", "issues": [{"code": "dup-name"}]}
    llm.queue(as_answer(usecase_ir()), as_answer(class_ir()))
    async with harness(model=True) as h:
        job_id, headers, _ = await start(h, mocked, signer)
        job = await in_review(h, job_id, headers)

    assert job["status"] == "failed" and job["error"]["code"] == "apply-failed"
    assert collab.applied == []


async def test_an_edit_approved_after_the_diagram_changed_is_refused(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    current = usecase_ir()
    collab.put("UcDiagram001", "usecase", current)
    answer = {**current, "actors": [*current["actors"], {"id": "a9", "name": "Auditor", "kind": "secondary"}]}
    answer["relations"] = [*current["relations"], {"id": "r99", "type": "association", "from": "a9", "to": "uc1"}]
    llm.queue(as_answer(answer))
    async with harness(model=True) as h:
        job_id, headers, _ = await start(
            h, mocked, signer, task="edit", diagramId="UcDiagram001", prompt="Add an auditor.", requirements="Library."
        )
        await in_review(h, job_id, headers)
        # Somebody edits the diagram while the proposal waits.
        collab.diagrams["UcDiagram001"]["ir"]["useCases"][0]["name"] = "Edited Meanwhile"
        approved = await h.client.post(f"/ai/jobs/{job_id}/approve", headers=headers)

    assert approved.status_code == 200
    assert approved.json()["status"] == "failed"
    assert approved.json()["error"]["code"] == "document-changed"
    assert collab.applied == []


def test_review_flag_is_optional_in_the_request() -> None:
    from app.domain.job import CreateJobRequest

    body = {"projectId": str(uuid4()), "task": "generate", "prompt": "x", "language": "en"}
    assert CreateJobRequest.model_validate(body).review is False
    assert CreateJobRequest.model_validate({**body, "review": True}).review is True
    with pytest.raises(ValueError):
        CreateJobRequest.model_validate({**body, "review": "maybe"})
