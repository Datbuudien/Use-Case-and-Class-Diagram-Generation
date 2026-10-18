"""Start-up recovery: jobs left queued or running by a previous process are marked as interrupted."""

from __future__ import annotations

from uuid import uuid4

from app.db.engine import session_factory
from app.db.repository import JobRepository, NewJob
from tests.conftest import FakeServices, HarnessFactory, Signer, bearer, read_events


def _new_job(user_id) -> NewJob:
    return NewJob(
        project_id=uuid4(),
        user_id=user_id,
        task="generate",
        targets=["usecase", "class"],
        diagram_id=None,
        language="en",
        prompt="p",
        prompt_hash="0" * 64,
        anonymized=True,
        input_chars=1,
        prompt_version="x",
        model_alias="uml-default",
    )


async def test_unfinished_jobs_are_interrupted_on_start(harness: HarnessFactory, fakes: FakeServices, signer: Signer):
    user_id = uuid4()
    token = signer.token(user_id)
    async with harness() as h:
        repo = JobRepository(session_factory(h.engine))
        # Rows a crashed process would leave behind: one still queued, one mid-run.
        queued = await repo.create(_new_job(user_id))
        running = await repo.create(_new_job(user_id))
        assert await repo.start(running.id)

    async with harness() as h:
        jobs = [(await h.client.get(f"/ai/jobs/{j.id}", headers=bearer(token))).json() for j in (queued, running)]
        events = await read_events(h.client, str(running.id), token)

    for job in jobs:
        assert job["status"] == "failed"
        assert job["stage"] == "failed"
        assert job["error"]["code"] == "interrupted"
    assert [e.event for e in events] == ["failed"]
    assert events[0].data["error"]["code"] == "interrupted"
