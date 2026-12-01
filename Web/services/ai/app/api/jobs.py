"""Job endpoints. The gateway strips `/api`, so `/api/ai/jobs` arrives here as `/ai/jobs`."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Header, Query, Response, status
from sse_starlette import EventSourceResponse

from app.api.deps import ServicesDep, UserDep
from app.api.problems import validation
from app.db.models import JobRow
from app.domain.job import ApproveRequest, CreateJobRequest, CreateJobResponse, JobPage, JobView, Stage
from app.jobs.bus import JobEvent
from app.jobs.service import proposal_view, to_view

router = APIRouter(prefix="/ai/jobs", tags=["jobs"])


@router.post("", status_code=status.HTTP_202_ACCEPTED, response_model=CreateJobResponse)
async def create_job(body: CreateJobRequest, user: UserDep, svc: ServicesDep, response: Response) -> CreateJobResponse:
    """Queue a generate or edit job; progress follows on the events stream."""

    job_id = await svc.jobs.create(user, body)
    response.headers["Location"] = f"/api/ai/jobs/{job_id}"
    return CreateJobResponse(job_id=job_id)


@router.get("", response_model=JobPage)
async def list_jobs(
    user: UserDep,
    svc: ServicesDep,
    mine: Annotated[bool, Query()] = False,
    page: Annotated[int, Query(ge=0)] = 0,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
    project_id: Annotated[UUID | None, Query(alias="projectId")] = None,
) -> JobPage:
    """The caller's own jobs, newest first, with the prompt shortened to 120 characters; `projectId` keeps those of
    one project. Only the caller's jobs are ever listed, so the filter needs no project permission check."""

    if not mine:
        raise validation("mine", "only mine=true is supported")
    return await svc.jobs.list_mine(user, page, size, project_id)


@router.get("/{job_id}", response_model=JobView)
async def get_job(job_id: UUID, user: UserDep, svc: ServicesDep) -> JobView:
    return to_view(await svc.jobs.get_owned(job_id, user))


@router.delete("/{job_id}", response_model=JobView)
async def cancel_job(job_id: UUID, user: UserDep, svc: ServicesDep) -> JobView:
    """Cancel a queued or running job; 409 once it has finished."""

    return to_view(await svc.jobs.cancel(job_id, user))


@router.post("/{job_id}/approve", response_model=JobView)
async def approve_job(job_id: UUID, user: UserDep, svc: ServicesDep, body: ApproveRequest | None = None) -> JobView:
    """Write the proposal of a job waiting for review (all diagrams, or those named); answers once it is written or
    has failed. A proposal is discarded with DELETE, like any job is cancelled."""

    diagrams = list(body.diagrams) if body is not None and body.diagrams is not None else None
    return to_view(await svc.jobs.approve(job_id, user, diagrams))


@router.get("/{job_id}/events", response_class=EventSourceResponse)
async def job_events(
    job_id: UUID,
    user: UserDep,
    svc: ServicesDep,
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
) -> EventSourceResponse:
    """Server-sent events: queued → generating_usecase → repairing → generating_class → (review →) applying, then
    exactly one of done | failed | cancelled, after which the stream ends. `review` carries the proposal {changeSet,
    diagrams, expiresAt} of a job asked with `review`. A reconnect with Last-Event-ID resumes after it."""

    row = await svc.jobs.get_owned(job_id, user)
    after = int(last_event_id) if last_event_id and last_event_id.isdigit() else 0
    events = svc.bus.subscribe(job_id, after) if svc.bus.knows(job_id) else _from_row(row)

    async def stream() -> AsyncIterator[dict[str, str]]:
        async for event in events:
            yield {"id": str(event.seq), "event": event.stage.value, "data": json.dumps(event.data)}

    return EventSourceResponse(
        stream(),
        ping=svc.settings.sse_ping_s,
        # Proxies in front of the gateway (nginx in the e2e stack) must pass every event on as it comes.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _from_row(row: JobRow) -> AsyncIterator[JobEvent]:
    """No live channel: the job ended long enough ago to be forgotten, or ran in a process that is gone. The stored
    state is all there is, sent as one event."""

    stage = Stage(row.stage)
    data: dict[str, Any] = {"jobId": str(row.id), "stage": stage.value, "status": row.status}
    if stage is Stage.DONE:
        data["snapshotId"] = str(row.snapshot_id) if row.snapshot_id else None
        data["changeSet"] = row.change_set or []
    elif stage is Stage.FAILED:
        data["error"] = row.error
    elif stage is Stage.REVIEW and (proposal := proposal_view(row)) is not None:
        data.update(proposal.model_dump(mode="json", by_alias=True))
    yield JobEvent(seq=0, stage=stage, data=data)
