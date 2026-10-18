"""Cancellation: a running job stops before applying, a queued job never starts, a finished job cannot be cancelled."""

from __future__ import annotations

import asyncio
from uuid import uuid4

from app.pipeline.stub import StubPipeline
from tests.conftest import FakeServices, HarnessFactory, Signer, bearer, job_body, read_events, wait_until


async def test_cancel_running_job(harness: HarnessFactory, fakes: FakeServices, signer: Signer):
    project_id, user_id = uuid4(), uuid4()
    fakes.grant(project_id, user_id, "editor")
    token = signer.token(user_id)
    async with harness(pipeline=StubPipeline(delay_s=0.3)) as h:
        job_id = (await h.client.post("/ai/jobs", json=job_body(project_id), headers=bearer(token))).json()["jobId"]

        async def job():
            return (await h.client.get(f"/ai/jobs/{job_id}", headers=bearer(token))).json()

        await wait_until(job, lambda j: j["stage"] == "generating_usecase")
        cancelled = await h.client.delete(f"/ai/jobs/{job_id}", headers=bearer(token))
        events = await read_events(h.client, job_id, token)
        # Long enough for the stub to have reached `applying` had it kept going.
        await asyncio.sleep(1)
        after = await job()
        again = await h.client.delete(f"/ai/jobs/{job_id}", headers=bearer(token))
        # The project is free for a new job straight away.
        next_job = await h.client.post("/ai/jobs", json=job_body(project_id), headers=bearer(token))

    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert [e.event for e in events] == ["queued", "generating_usecase", "cancelled"]
    assert after["status"] == "cancelled"
    assert after["stage"] == "cancelled"
    assert after["finishedAt"]
    assert after["changeSet"] is None
    assert len(after["steps"]) <= 1
    assert again.status_code == 409
    assert again.json()["type"].endswith("/job-finished")
    assert next_job.status_code == 202


async def test_cancel_queued_job_never_runs_it(harness: HarnessFactory, fakes: FakeServices, signer: Signer):
    first_project, second_project, user_id = uuid4(), uuid4(), uuid4()
    fakes.grant(first_project, user_id, "editor")
    fakes.grant(second_project, user_id, "editor")
    token = signer.token(user_id)
    # One worker: the second job waits in the queue behind the first.
    async with harness(pipeline=StubPipeline(delay_s=0.1), worker_concurrency=1) as h:
        first = (await h.client.post("/ai/jobs", json=job_body(first_project), headers=bearer(token))).json()["jobId"]
        second = (await h.client.post("/ai/jobs", json=job_body(second_project), headers=bearer(token))).json()["jobId"]
        cancelled = await h.client.delete(f"/ai/jobs/{second}", headers=bearer(token))
        second_events = await read_events(h.client, second, token)
        first_events = await read_events(h.client, first, token)
        await asyncio.sleep(0.2)
        second_job = (await h.client.get(f"/ai/jobs/{second}", headers=bearer(token))).json()

    assert cancelled.status_code == 200
    assert [e.event for e in second_events] == ["queued", "cancelled"]
    assert first_events[-1].event == "done"
    assert second_job["status"] == "cancelled"
    assert second_job["startedAt"] is None
    assert second_job["steps"] == []


async def test_cannot_cancel_finished_job(harness: HarnessFactory, fakes: FakeServices, signer: Signer):
    project_id, user_id = uuid4(), uuid4()
    fakes.grant(project_id, user_id, "editor")
    token = signer.token(user_id)
    async with harness() as h:
        job_id = (await h.client.post("/ai/jobs", json=job_body(project_id), headers=bearer(token))).json()["jobId"]
        await read_events(h.client, job_id, token)
        response = await h.client.delete(f"/ai/jobs/{job_id}", headers=bearer(token))
        job = (await h.client.get(f"/ai/jobs/{job_id}", headers=bearer(token))).json()
    assert response.status_code == 409
    assert job["status"] == "succeeded"
