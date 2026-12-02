"""Persistence of jobs and their steps. Every status change is a guarded UPDATE, so a cancel that races with the
worker finishing a job leaves exactly one of them in effect."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import JobRow, JobStepRow
from app.domain.job import ACTIVE_STATUSES, JobStatus, Stage


class ActiveJobExists(Exception):
    """The project already has a queued or running job."""


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class NewJob:
    project_id: UUID
    user_id: UUID
    task: str
    targets: list[str]
    diagram_id: str | None
    language: str
    prompt: str
    prompt_hash: str
    anonymized: bool
    input_chars: int
    prompt_version: str
    model_alias: str
    requirements_source: str | None = None
    diagram_ids: dict[str, str] = field(default_factory=dict)
    review: bool = False


@dataclass(frozen=True)
class StepRecord:
    step: str
    attempt: int
    model: str
    requested_model: str | None = None
    outcome: str | None = None
    error_code: str | None = None
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: int = 0
    lint_errors: Sequence[dict[str, Any]] = field(default_factory=tuple)
    fixes: Sequence[str] = field(default_factory=tuple)
    cache_hit: bool = False
    cost_usd: float = 0.0
    fallback: bool = False


class JobRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def create(self, job: NewJob) -> JobRow:
        row = JobRow(
            id=uuid4(),
            project_id=job.project_id,
            user_id=job.user_id,
            task=job.task,
            targets=list(job.targets),
            diagram_id=job.diagram_id,
            diagram_ids=dict(job.diagram_ids) or None,
            language=job.language,
            status=JobStatus.QUEUED.value,
            stage=Stage.QUEUED.value,
            prompt=job.prompt,
            prompt_hash=job.prompt_hash,
            anonymized=job.anonymized,
            requirements_source=job.requirements_source,
            input_chars=job.input_chars,
            prompt_version=job.prompt_version,
            model_alias=job.model_alias,
            review=job.review,
            created_at=_now(),
            steps=[],
        )
        async with self._sessions() as session:
            session.add(row)
            try:
                await session.commit()
            except IntegrityError as error:
                # Only the partial unique index on active jobs can be violated by an insert with a fresh id.
                raise ActiveJobExists(str(job.project_id)) from error
        return row

    async def get(self, job_id: UUID) -> JobRow | None:
        async with self._sessions() as session:
            return await session.get(JobRow, job_id)

    async def list_for_user(
        self, user_id: UUID, page: int, size: int, project_id: UUID | None = None
    ) -> tuple[list[JobRow], int]:
        where = [JobRow.user_id == user_id]
        if project_id is not None:
            where.append(JobRow.project_id == project_id)
        async with self._sessions() as session:
            total = await session.scalar(select(func.count()).select_from(JobRow).where(*where))
            rows = await session.scalars(
                select(JobRow)
                .where(*where)
                .order_by(JobRow.created_at.desc(), JobRow.id)
                .offset(page * size)
                .limit(size)
            )
            return list(rows), int(total or 0)

    async def latest_generate_prompt(self, project_id: UUID) -> str | None:
        """The stored prompt of the project's most recent successful generate job (masked unless raw is stored)."""

        async with self._sessions() as session:
            return await session.scalar(
                select(JobRow.prompt)
                .where(
                    JobRow.project_id == project_id,
                    JobRow.task == "generate",
                    JobRow.status == JobStatus.SUCCEEDED.value,
                )
                .order_by(JobRow.finished_at.desc())
                .limit(1)
            )

    async def start(self, job_id: UUID) -> bool:
        """queued → running; False when the job was cancelled while it waited."""

        return await self._transition(
            job_id, (JobStatus.QUEUED.value,), status=JobStatus.RUNNING.value, started_at=_now()
        )

    async def set_stage(self, job_id: UUID, stage: Stage) -> bool:
        return await self._transition(job_id, (JobStatus.RUNNING.value,), stage=stage.value)

    async def await_review(self, job_id: UUID, proposal: dict[str, Any]) -> bool:
        """running → running at stage review, with what apply would write; False when cancelled meanwhile."""

        return await self._transition(job_id, (JobStatus.RUNNING.value,), stage=Stage.REVIEW.value, proposal=proposal)

    async def set_edit_steps(self, job_id: UUID, steps: list[dict[str, Any]]) -> bool:
        """The steps of a split edit and what became of each so far; False once the job is no longer running."""

        return await self._transition(job_id, (JobStatus.RUNNING.value,), edit_steps=steps)

    async def leave_review(self, job_id: UUID) -> bool:
        """review → applying, once: a second approval (another tab, a double click) finds the stage moved on."""

        async with self._sessions() as session:
            result = await session.execute(
                update(JobRow)
                .where(
                    JobRow.id == job_id,
                    JobRow.status == JobStatus.RUNNING.value,
                    JobRow.stage == Stage.REVIEW.value,
                )
                .values(stage=Stage.APPLYING.value)
                .execution_options(synchronize_session=False)
            )
            await session.commit()
            return bool(result.rowcount)  # type: ignore[attr-defined]

    async def in_review(self) -> list[JobRow]:
        async with self._sessions() as session:
            rows = await session.scalars(
                select(JobRow).where(JobRow.status == JobStatus.RUNNING.value, JobRow.stage == Stage.REVIEW.value)
            )
            return list(rows)

    async def add_step(self, job_id: UUID, step: StepRecord) -> None:
        async with self._sessions() as session:
            last = await session.scalar(select(func.max(JobStepRow.seq)).where(JobStepRow.job_id == job_id))
            session.add(
                JobStepRow(
                    id=uuid4(),
                    job_id=job_id,
                    seq=(last or 0) + 1,
                    step=step.step,
                    attempt=step.attempt,
                    requested_model=step.requested_model,
                    model=step.model,
                    outcome=step.outcome,
                    error_code=step.error_code,
                    tokens_in=step.tokens_in,
                    tokens_out=step.tokens_out,
                    latency_ms=step.latency_ms,
                    lint_errors=list(step.lint_errors),
                    fixes=list(step.fixes),
                    cache_hit=step.cache_hit,
                    cost_usd=step.cost_usd,
                    fallback=step.fallback,
                    created_at=_now(),
                )
            )
            await session.commit()

    async def succeed(
        self,
        job_id: UUID,
        snapshot_id: UUID | None,
        change_set: list[dict[str, Any]],
        warnings: list[dict[str, Any]] | None = None,
        final_ir: list[dict[str, Any]] | None = None,
    ) -> bool:
        return await self._transition(
            job_id,
            (JobStatus.RUNNING.value,),
            status=JobStatus.SUCCEEDED.value,
            stage=Stage.DONE.value,
            snapshot_id=snapshot_id,
            change_set=change_set,
            warnings=warnings or None,
            final_ir=final_ir or None,
            finished_at=_now(),
        )

    async def fail(self, job_id: UUID, error: dict[str, Any]) -> bool:
        return await self._transition(
            job_id,
            ACTIVE_STATUSES,
            status=JobStatus.FAILED.value,
            stage=Stage.FAILED.value,
            error=error,
            finished_at=_now(),
        )

    async def cancel(self, job_id: UUID, error: dict[str, Any] | None = None) -> bool:
        return await self._transition(
            job_id,
            ACTIVE_STATUSES,
            status=JobStatus.CANCELLED.value,
            stage=Stage.CANCELLED.value,
            finished_at=_now(),
            **({"error": error} if error else {}),
        )

    async def fail_interrupted(self, error: dict[str, Any]) -> int:
        """At start-up: whatever was queued or running belonged to a process that is gone — except a proposal
        waiting for review, which is stored whole and can still be approved."""

        async with self._sessions() as session:
            result = await session.execute(
                update(JobRow)
                .where(JobRow.status.in_(ACTIVE_STATUSES), JobRow.stage != Stage.REVIEW.value)
                .values(status=JobStatus.FAILED.value, stage=Stage.FAILED.value, error=error, finished_at=_now())
            )
            await session.commit()
            return int(result.rowcount or 0)  # type: ignore[attr-defined]

    async def _transition(self, job_id: UUID, from_statuses: Sequence[str], **values: Any) -> bool:
        async with self._sessions() as session:
            result = await session.execute(
                update(JobRow)
                .where(JobRow.id == job_id, JobRow.status.in_(from_statuses))
                .values(**values)
                .execution_options(synchronize_session=False)
            )
            await session.commit()
            return bool(result.rowcount)  # type: ignore[attr-defined]
