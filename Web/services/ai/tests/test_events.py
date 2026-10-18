"""The progress stream: stage order with the stub pipeline, failure payload, resume and late clients."""

from __future__ import annotations

import asyncio

from app.pipeline.stub import StubPipeline
from tests.conftest import FakeServices, HarnessFactory, Signer, bearer, job_body, new_ids, read_events


async def _run_job(h, fakes: FakeServices, signer: Signer, **body):
    project_id, user_id = new_ids()
    fakes.grant(project_id, user_id, "editor")
    token = signer.token(user_id)
    response = await h.client.post("/ai/jobs", json=job_body(project_id, **body), headers=bearer(token))
    assert response.status_code == 202, response.text
    return response.json()["jobId"], token


async def test_stage_order_with_repair(harness: HarnessFactory, fakes: FakeServices, signer: Signer):
    async with harness(pipeline=StubPipeline(repair_on={"usecase"})) as h:
        job_id, token = await _run_job(h, fakes, signer)
        events = await read_events(h.client, job_id, token)
        job = (await h.client.get(f"/ai/jobs/{job_id}", headers=bearer(token))).json()

    assert [e.event for e in events] == [
        "queued",
        "generating_usecase",
        "repairing",
        "generating_class",
        "applying",
        "done",
    ]
    assert [e.id for e in events] == ["1", "2", "3", "4", "5", "6"]
    assert all(e.data["jobId"] == job_id and e.data["stage"] == e.event for e in events)
    repairing = events[2].data
    assert repairing["step"] == "usecase"
    assert repairing["attempt"] == 1
    assert repairing["lintErrors"][0]["code"] == "stub"
    done = events[-1].data
    assert done["status"] == "succeeded"
    assert done["changeSet"] == []
    assert done["snapshotId"] is None
    # Two attempts at the use case diagram (the second is the repair), one at the class diagram.
    assert [(s["step"], s["attempt"]) for s in job["steps"]] == [("usecase", 0), ("usecase", 1), ("class", 0)]
    assert job["steps"][0]["lintErrors"] == [{"code": "stub", "path": "usecase", "message": "stub lint error"}]


async def test_failure_carries_code_message_and_lint_errors(
    harness: HarnessFactory, fakes: FakeServices, signer: Signer
):
    async with harness(pipeline=StubPipeline(fail_on="class")) as h:
        job_id, token = await _run_job(h, fakes, signer)
        events = await read_events(h.client, job_id, token)
        job = (await h.client.get(f"/ai/jobs/{job_id}", headers=bearer(token))).json()

    assert [e.event for e in events] == ["queued", "generating_usecase", "generating_class", "failed"]
    error = events[-1].data["error"]
    assert error["code"] == "lint-unrecoverable"
    assert error["message"] == "class diagram failed lint"
    assert error["lintErrors"] == [{"code": "stub", "path": "class", "message": "stub lint error"}]
    assert job["status"] == "failed"
    assert job["error"] == error
    assert job["changeSet"] is None


async def test_unexpected_error_is_reported_without_details(
    harness: HarnessFactory, fakes: FakeServices, signer: Signer
):
    class Broken:
        async def run(self, ctx):
            raise RuntimeError("secret internals")

    async with harness(pipeline=Broken()) as h:
        job_id, token = await _run_job(h, fakes, signer)
        events = await read_events(h.client, job_id, token)
    assert events[-1].event == "failed"
    assert events[-1].data["error"] == {"code": "internal", "message": "the job failed unexpectedly"}


async def test_job_timeout(harness: HarnessFactory, fakes: FakeServices, signer: Signer):
    async with harness(pipeline=StubPipeline(delay_s=1), job_timeout_s=0.05) as h:
        job_id, token = await _run_job(h, fakes, signer)
        events = await read_events(h.client, job_id, token)
    assert [e.event for e in events] == ["queued", "generating_usecase", "failed"]
    assert events[-1].data["error"]["code"] == "job-timeout"


async def test_resume_after_last_event_id(harness: HarnessFactory, fakes: FakeServices, signer: Signer):
    async with harness() as h:
        job_id, token = await _run_job(h, fakes, signer)
        await read_events(h.client, job_id, token)
        resumed = await read_events(h.client, job_id, token, **{"Last-Event-ID": "3"})
    assert [(e.id, e.event) for e in resumed] == [("4", "applying"), ("5", "done")]


async def test_client_subscribing_mid_job_gets_the_whole_sequence(
    harness: HarnessFactory, fakes: FakeServices, signer: Signer
):
    async with harness(pipeline=StubPipeline(delay_s=0.05)) as h:
        job_id, token = await _run_job(h, fakes, signer)
        early, late = await asyncio.gather(
            read_events(h.client, job_id, token),
            _later(read_events(h.client, job_id, token), 0.08),
        )
    expected = ["queued", "generating_usecase", "generating_class", "applying", "done"]
    assert [e.event for e in early] == expected
    assert [e.event for e in late] == expected


async def _later(coro, delay: float):
    await asyncio.sleep(delay)
    return await coro


async def test_finished_job_forgotten_by_the_bus_is_read_from_the_database(
    harness: HarnessFactory, fakes: FakeServices, signer: Signer
):
    async with harness(event_retention_s=0) as h:
        job_id, token = await _run_job(h, fakes, signer)
        await read_events(h.client, job_id, token)
        await asyncio.sleep(0.05)
        events = await read_events(h.client, job_id, token)
    assert len(events) == 1
    assert events[0].event == "done"
    assert events[0].id == "0"
    assert events[0].data == {
        "jobId": job_id,
        "stage": "done",
        "status": "succeeded",
        "snapshotId": None,
        "changeSet": [],
    }
