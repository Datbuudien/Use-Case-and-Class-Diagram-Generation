"""In-process job queue: a fixed number of workers take job ids from an asyncio queue and run the pipeline."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Collection
from datetime import UTC, datetime, timedelta
from enum import Enum
from typing import Any
from uuid import UUID

from app.db.models import JobRow
from app.db.repository import JobRepository
from app.domain.job import ErrorCode, JobStatus, JobTask, Stage
from app.jobs.bus import EventBus
from app.pipeline.base import JobContext, JobInput, Pipeline, PipelineFailed, PipelineResult
from app.usage.events import Events, NoEvents

log = logging.getLogger(__name__)


class CancelOutcome(Enum):
    CANCELLED = "cancelled"
    FINISHED = "finished"
    # The diagrams are being written; stopping now could leave the document changed and the job "cancelled".
    APPLYING = "applying"


class ApproveOutcome(Enum):
    APPLIED = "applied"
    FAILED = "failed"
    # Not (or no longer) waiting for review: never proposed, already approved, discarded, expired.
    NOT_IN_REVIEW = "not-in-review"
    # None of the diagrams asked for is in the proposal.
    NOTHING_SELECTED = "nothing-selected"


def job_input(row: JobRow) -> JobInput:
    """Enough of a stored job for apply, which needs who and where, not the prompt."""

    return JobInput(
        id=row.id,
        project_id=row.project_id,
        user_id=row.user_id,
        task=JobTask(row.task),
        targets=tuple(row.targets),  # type: ignore[arg-type]
        diagram_id=row.diagram_id,
        language=row.language,
        prompt=row.prompt,
        diagram_ids=dict(row.diagram_ids or {}),
        review=row.review,
    )


class JobRunner:
    def __init__(
        self,
        repo: JobRepository,
        bus: EventBus,
        pipeline: Pipeline,
        *,
        concurrency: int,
        job_timeout_s: float,
        events: Events | None = None,
        review_ttl_s: float = 1800,
        review_sweep_s: float = 30,
    ) -> None:
        self._repo = repo
        self._bus = bus
        self._pipeline = pipeline
        self._concurrency = concurrency
        self._job_timeout_s = job_timeout_s
        self._events: Events = events or NoEvents()
        self._queue: asyncio.Queue[JobInput] = asyncio.Queue()
        self._workers: list[asyncio.Task[None]] = []
        self._running: dict[UUID, asyncio.Task[None]] = {}
        # Jobs a user cancelled while they ran: their task is cancelled, and nothing but `cancelled` may follow.
        self._cancelled: set[UUID] = set()
        # Jobs past the point of no return: their apply call has been or is about to be sent.
        self._applying: set[UUID] = set()
        self._review_ttl_s = review_ttl_s
        self._review_sweep_s = review_sweep_s
        self._sweeper: asyncio.Task[None] | None = None

    async def start(self) -> None:
        self._workers = [asyncio.create_task(self._work(), name=f"ai-worker-{n}") for n in range(self._concurrency)]
        self._sweeper = asyncio.create_task(self._sweep_reviews(), name="ai-review-sweeper")

    async def stop(self) -> None:
        if self._sweeper is not None:
            self._sweeper.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._sweeper
        tasks = [*self._workers, *self._running.values()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._workers.clear()

    async def submit(self, job: JobInput) -> None:
        self._bus.open(job.id)
        self._bus.publish(job.id, Stage.QUEUED, status=JobStatus.QUEUED.value)
        # Announced before a worker can take it, so `ai.job.queued` always precedes `ai.job.running`.
        await self._job_event(job.id, "queued")
        self._queue.put_nowait(job)

    async def cancel(self, job_id: UUID, error: dict[str, Any] | None = None) -> CancelOutcome:
        """Cancel a queued or running job, unless it has ended or is already writing its diagrams. A proposal waiting
        for review is discarded the same way."""

        # Both checks below and _enter_apply run without an await in between, so a cancel and the start of an apply
        # cannot both win.
        if job_id in self._applying:
            return CancelOutcome.APPLYING
        # Marked before the status write: a worker that has just moved this job to `running` checks the mark before
        # it starts the pipeline, and the pipeline checks it before applying, so a cancel landing in between is seen.
        self._cancelled.add(job_id)
        if not await self._repo.cancel(job_id, error):
            self._cancelled.discard(job_id)
            return CancelOutcome.FINISHED
        task = self._running.get(job_id)
        if task is not None:
            task.cancel()
        # A queued job is skipped when a worker takes it, because its status is no longer `queued`.
        extra = {"error": error} if error else {}
        self._bus.publish(job_id, Stage.CANCELLED, status=JobStatus.CANCELLED.value, **extra)
        await self._job_event(job_id, "cancelled")
        if job_id not in self._running:
            # Nothing runs for it (queued, or waiting for review): no worker will clear the mark.
            self._cancelled.discard(job_id)
        return CancelOutcome.CANCELLED

    def _enter_apply(self, job_id: UUID) -> bool:
        if job_id in self._cancelled:
            return False
        self._applying.add(job_id)
        return True

    async def _work(self) -> None:
        while True:
            job = await self._queue.get()
            try:
                if not await self._repo.start(job.id) or job.id in self._cancelled:
                    continue
                await self._job_event(job.id, "running")
                task = asyncio.create_task(self._run(job), name=f"ai-job-{job.id}")
                self._running[job.id] = task
                try:
                    await asyncio.shield(task)
                except asyncio.CancelledError:
                    if not task.done():
                        # The worker itself is being stopped: take the job down with it. The next start marks it
                        # as interrupted.
                        task.cancel()
                        raise
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Worker could not process job %s", job.id)
            finally:
                self._running.pop(job.id, None)
                self._cancelled.discard(job.id)
                self._applying.discard(job.id)
                self._queue.task_done()

    async def _run(self, job: JobInput) -> None:
        ctx = JobContext(job, self._repo, self._bus)
        log.info("Job %s started (task=%s)", job.id, job.task.value)
        try:
            # The time limit covers the model work; the apply call has its own HTTP timeout and is never cut off
            # halfway, or the document could change under a job reported as timed out.
            async with asyncio.timeout(self._job_timeout_s):
                prepared = await self._pipeline.prepare(ctx)
            if job.review:
                await self._propose(ctx, prepared)
                return
            if not self._enter_apply(job.id):
                log.info("Job %s cancelled before apply", job.id)
                return
            await ctx.stage(Stage.APPLYING)
            result = await self._pipeline.apply(ctx, prepared)
        except asyncio.CancelledError:
            if job.id in self._cancelled:
                # Status and the `cancelled` event were written by cancel(); the job simply stops here.
                log.info("Job %s cancelled", job.id)
                return
            raise
        except TimeoutError:
            await self._fail(job, {"code": ErrorCode.JOB_TIMEOUT.value, "message": "the job took too long"})
            return
        except PipelineFailed as failure:
            await self._fail(job, failure.as_error())
            return
        except Exception:
            log.exception("Job %s failed", job.id)
            await self._fail(job, {"code": ErrorCode.INTERNAL.value, "message": "the job failed unexpectedly"})
            return

        await self._succeed(job, result)

    async def _propose(self, ctx: JobContext, prepared: Any) -> None:
        """Stop at stage review with what apply would change. The worker is free again; the proposal waits in the
        database for approve() or a discard, or expires."""

        job = ctx.job
        proposal = await self._pipeline.propose(ctx, prepared)
        now = datetime.now(UTC)
        stored = {
            "plan": proposal.plan,
            "changeSet": proposal.change_set,
            "diagrams": proposal.diagrams,
            "reviewAt": now.isoformat(),
            "expiresAt": (now + timedelta(seconds=self._review_ttl_s)).isoformat(),
        }
        if job.id in self._cancelled or not await self._repo.await_review(job.id, stored):
            return
        # A split edit names its steps above the change set (the job detail has them as `editSteps` too).
        steps = {"editSteps": proposal.edit_steps} if proposal.edit_steps else {}
        self._bus.publish(
            job.id,
            Stage.REVIEW,
            changeSet=proposal.change_set,
            diagrams=proposal.diagrams,
            expiresAt=stored["expiresAt"],
            **steps,
        )
        log.info("Job %s waits for review: %d change(s)", job.id, len(proposal.change_set))

    async def approve(self, row: JobRow, diagrams: Collection[str] | None = None) -> ApproveOutcome:
        """Write a proposal the person approved, all of it or only some of its diagrams."""

        if row.status != JobStatus.RUNNING.value or row.stage != Stage.REVIEW.value or not row.proposal:
            return ApproveOutcome.NOT_IN_REVIEW
        proposed = {d["type"] for d in row.proposal.get("diagrams", [])}
        if diagrams is not None and not proposed & set(diagrams):
            return ApproveOutcome.NOTHING_SELECTED
        prepared = self._pipeline.restore(row.proposal["plan"], diagrams)
        if row.id in self._applying or not await self._repo.leave_review(row.id):
            return ApproveOutcome.NOT_IN_REVIEW
        self._applying.add(row.id)
        try:
            self._bus.publish(row.id, Stage.APPLYING)
            # Shielded: a client that hangs up mid-request must not stop a write halfway.
            return await asyncio.shield(self._apply_approved(job_input(row), prepared))
        finally:
            self._applying.discard(row.id)

    async def _apply_approved(self, job: JobInput, prepared: Any) -> ApproveOutcome:
        ctx = JobContext(job, self._repo, self._bus)
        try:
            result = await self._pipeline.apply(ctx, prepared)
        except PipelineFailed as failure:
            await self._fail(job, failure.as_error())
            return ApproveOutcome.FAILED
        except Exception:
            log.exception("Job %s failed while applying an approved proposal", job.id)
            await self._fail(job, {"code": ErrorCode.INTERNAL.value, "message": "the job failed unexpectedly"})
            return ApproveOutcome.FAILED
        await self._succeed(job, result)
        return ApproveOutcome.APPLIED

    async def _sweep_reviews(self) -> None:
        """Discards proposals nobody decided on in time: one waiting holds its project."""

        while True:
            await asyncio.sleep(self._review_sweep_s)
            try:
                now = datetime.now(UTC)
                for row in await self._repo.in_review():
                    expires = (row.proposal or {}).get("expiresAt")
                    if expires and datetime.fromisoformat(expires) <= now:
                        log.info("Job %s: review expired", row.id)
                        await self.cancel(
                            row.id,
                            {"code": ErrorCode.REVIEW_EXPIRED.value, "message": "nobody approved the proposal in time"},
                        )
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Review sweep failed")

    async def _succeed(self, job: JobInput, result: PipelineResult) -> None:
        if await self._repo.succeed(
            job.id, result.snapshot_id, result.change_set, result.warnings, final_ir=result.final_ir
        ):
            self._bus.publish(
                job.id,
                Stage.DONE,
                status=JobStatus.SUCCEEDED.value,
                snapshotId=str(result.snapshot_id) if result.snapshot_id else None,
                changeSet=result.change_set,
                warnings=result.warnings,
            )
            log.info("Job %s succeeded", job.id)
            await self._job_event(job.id, "succeeded")

    async def _fail(self, job: JobInput, error: dict[str, object]) -> None:
        if await self._repo.fail(job.id, error):
            self._bus.publish(job.id, Stage.FAILED, status=JobStatus.FAILED.value, error=error)
            log.info("Job %s failed: %s", job.id, error["code"])
            await self._job_event(job.id, "failed")

    async def _job_event(self, job_id: UUID, kind: str) -> None:
        row = await self._repo.get(job_id)
        if row is not None:
            await self._events.publish(f"ai.job.{kind}", job_event_payload(row))


def job_event_payload(row: JobRow) -> dict[str, object]:
    duration = (
        int((row.finished_at - row.created_at).total_seconds() * 1000) if row.finished_at and row.created_at else None
    )
    return {
        "jobId": str(row.id),
        "userId": str(row.user_id),
        "projectId": str(row.project_id),
        "task": row.task,
        "status": row.status,
        "durationMs": duration,
        "totalTokensIn": sum(s.tokens_in for s in row.steps),
        "totalTokensOut": sum(s.tokens_out for s in row.steps),
        "repairRounds": max((s.attempt for s in row.steps), default=0),
        "errorCode": (row.error or {}).get("code"),
        "warningCount": len(row.warnings or []),
    }
