"""Use cases behind the job endpoints: who may start a job, what is stored, who may see or cancel it."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from uuid import UUID

from app.api.guards import clean_prompt, require_editor, require_quota
from app.api.problems import ApiProblem, validation
from app.auth.jwks import Principal
from app.clients.project import ProjectClient
from app.contract import PROMPT_VERSION
from app.db.models import JobRow
from app.db.repository import ActiveJobExists, JobRepository, NewJob
from app.domain import prompt_text
from app.domain.job import (
    DIAGRAM_ORDER,
    CreateJobRequest,
    DiagramType,
    EditStepView,
    JobError,
    JobPage,
    JobStatus,
    JobSummary,
    JobTask,
    JobView,
    ProposalView,
    ProposedDiagram,
    RequirementsSource,
    Stage,
    StepOutcome,
    StepView,
)
from app.jobs.runner import ApproveOutcome, CancelOutcome, JobRunner
from app.pipeline.base import JobInput
from app.settings import Settings
from app.usage.quota import Quota

log = logging.getLogger(__name__)

SUMMARY_PROMPT_CHARS = 120


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    # SQLite (unit tests) hands back naive datetimes; every value written here is UTC.
    return (value if value.tzinfo else value.replace(tzinfo=UTC)).isoformat()


def _targets(request: CreateJobRequest) -> list[DiagramType]:
    if request.task is JobTask.EDIT:
        if request.targets is not None:
            raise validation("targets", "targets is not used by edit; the diagram is chosen by diagramId")
        if request.diagram_id is None:
            raise validation("diagramId", "diagramId is required for edit")
        if request.diagram_ids is not None:
            raise validation("diagramIds", "diagramIds is only used by generate")
        return []
    targets = request.targets or list(DIAGRAM_ORDER)
    if len(set(targets)) != len(targets):
        raise validation("targets", "targets must not repeat a diagram type")
    if request.diagram_id is not None and len(targets) != 1:
        raise validation("diagramId", "diagramId needs exactly one target")
    if request.diagram_ids is not None:
        if request.diagram_id is not None:
            raise validation("diagramIds", "give diagramId or diagramIds, not both")
        if not set(request.diagram_ids) <= set(targets):
            raise validation("diagramIds", "diagramIds may only name diagrams of the targets")
        if len(set(request.diagram_ids.values())) != len(request.diagram_ids):
            raise validation("diagramIds", "each diagram kind needs its own diagram")
    return [d for d in DIAGRAM_ORDER if d in targets]


def _diagram_ids(request: CreateJobRequest, targets: list[DiagramType]) -> dict[str, str]:
    """Where each generated kind goes; empty for an edit (its one diagram is diagramId)."""

    if request.task is JobTask.EDIT:
        return {}
    if request.diagram_ids is not None:
        return dict(request.diagram_ids)
    return {targets[0]: request.diagram_id} if request.diagram_id is not None else {}


def proposal_view(row: JobRow) -> ProposalView | None:
    """The proposal a job waiting for review shows; None at any other stage."""

    if row.stage != Stage.REVIEW.value or not row.proposal:
        return None
    return ProposalView(
        change_set=row.proposal.get("changeSet", []),
        diagrams=[ProposedDiagram.model_validate(d) for d in row.proposal.get("diagrams", [])],
        expires_at=row.proposal.get("expiresAt", ""),
    )


def to_view(row: JobRow) -> JobView:
    return JobView(
        id=row.id,
        project_id=row.project_id,
        task=JobTask(row.task),
        targets=row.targets,  # type: ignore[arg-type]
        diagram_id=row.diagram_id,
        diagram_ids=row.diagram_ids or {},
        language=row.language,
        status=JobStatus(row.status),
        stage=Stage(row.stage),
        prompt=row.prompt,
        anonymized=row.anonymized,
        requirements_source=RequirementsSource(row.requirements_source) if row.requirements_source else None,
        prompt_version=row.prompt_version,
        model_alias=row.model_alias,
        snapshot_id=row.snapshot_id,
        change_set=row.change_set,
        warnings=row.warnings,
        error=JobError.model_validate(row.error) if row.error else None,
        steps=[
            StepView(
                seq=s.seq,
                step=s.step,
                attempt=s.attempt,
                requested_model=s.requested_model,
                model=s.model,
                outcome=StepOutcome(s.outcome) if s.outcome else None,
                error_code=s.error_code,
                tokens_in=s.tokens_in,
                tokens_out=s.tokens_out,
                latency_ms=s.latency_ms,
                cache_hit=s.cache_hit,
                cost_usd=float(s.cost_usd) if s.cost_usd is not None else None,
                fallback=s.fallback,
                lint_errors=s.lint_errors,
                fixes=s.fixes,
            )
            for s in row.steps
        ],
        created_at=_iso(row.created_at) or "",
        started_at=_iso(row.started_at),
        finished_at=_iso(row.finished_at),
        review=row.review,
        proposal=proposal_view(row),
        edit_steps=[EditStepView.model_validate(s) for s in row.edit_steps] if row.edit_steps else None,
    )


class JobService:
    def __init__(
        self, settings: Settings, repo: JobRepository, runner: JobRunner, projects: ProjectClient, quota: Quota
    ) -> None:
        self._settings = settings
        self._repo = repo
        self._runner = runner
        self._projects = projects
        self._quota = quota

    async def create(self, principal: Principal, request: CreateJobRequest) -> UUID:
        prompt = clean_prompt(request.prompt, self._settings.max_prompt_chars)
        targets = _targets(request)
        if request.requirements is not None and request.task is not JobTask.EDIT:
            raise validation("requirements", "requirements is only used by edit; a generate uses its prompt")
        await require_editor(self._projects, request.project_id, principal.user_id)
        await require_quota(self._quota, principal.user_id)
        requirements, source = await self._requirements(request, prompt)

        stored = prompt_text.for_storage(prompt, store_raw=self._settings.store_raw_prompt)
        try:
            row = await self._repo.create(
                NewJob(
                    project_id=request.project_id,
                    user_id=principal.user_id,
                    task=request.task.value,
                    targets=list(targets),
                    diagram_id=request.diagram_id,
                    diagram_ids=_diagram_ids(request, targets),
                    language=request.language,
                    prompt=stored.text,
                    prompt_hash=stored.sha256,
                    anonymized=stored.anonymized,
                    requirements_source=source.value,
                    input_chars=stored.input_chars,
                    prompt_version=PROMPT_VERSION,
                    model_alias=self._settings.model_alias,
                    review=request.review,
                )
            )
        except ActiveJobExists as error:
            raise ApiProblem(
                409, "job-in-progress", "An AI job is already running on this project; wait for it or cancel it"
            ) from error
        await self._runner.submit(
            JobInput(
                id=row.id,
                project_id=row.project_id,
                user_id=row.user_id,
                task=request.task,
                targets=tuple(targets),
                diagram_id=row.diagram_id,
                diagram_ids=dict(row.diagram_ids or {}),
                language=row.language,
                prompt=prompt,
                requirements=requirements,
                review=request.review,
            )
        )
        # Never the prompt itself at INFO: it is the user's text.
        log.info(
            "Job %s queued: project=%s task=%s targets=%s chars=%d",
            row.id,
            row.project_id,
            row.task,
            ",".join(targets) or "-",
            stored.input_chars,
        )
        return row.id

    async def get_owned(self, job_id: UUID, principal: Principal) -> JobRow:
        row = await self._repo.get(job_id)
        # Somebody else's job answers exactly like a job that does not exist.
        if row is None or row.user_id != principal.user_id:
            raise ApiProblem(404, "not-found", "No such AI job")
        return row

    async def list_mine(self, principal: Principal, page: int, size: int, project_id: UUID | None = None) -> JobPage:
        rows, total = await self._repo.list_for_user(principal.user_id, page, size, project_id)
        return JobPage(
            items=[
                JobSummary(
                    id=r.id,
                    project_id=r.project_id,
                    task=JobTask(r.task),
                    status=JobStatus(r.status),
                    stage=Stage(r.stage),
                    prompt=r.prompt[:SUMMARY_PROMPT_CHARS],
                    prompt_truncated=len(r.prompt) > SUMMARY_PROMPT_CHARS,
                    created_at=_iso(r.created_at) or "",
                    finished_at=_iso(r.finished_at),
                )
                for r in rows
            ],
            page=page,
            size=size,
            total=total,
        )

    async def cancel(self, job_id: UUID, principal: Principal) -> JobRow:
        await self.get_owned(job_id, principal)
        outcome = await self._runner.cancel(job_id)
        if outcome is CancelOutcome.FINISHED:
            raise ApiProblem(409, "job-finished", "The AI job has already finished")
        if outcome is CancelOutcome.APPLYING:
            raise ApiProblem(409, "job-applying", "The AI change is being written to the diagram and cannot be stopped")
        return await self.get_owned(job_id, principal)

    async def approve(self, job_id: UUID, principal: Principal, diagrams: list[str] | None) -> JobRow:
        """Write the proposal of a job waiting for review: 409 when it is not (or no longer) waiting."""

        row = await self.get_owned(job_id, principal)
        outcome = await self._runner.approve(row, diagrams)
        if outcome is ApproveOutcome.NOT_IN_REVIEW:
            raise ApiProblem(409, "job-not-in-review", "The AI job is not waiting for review")
        if outcome is ApproveOutcome.NOTHING_SELECTED:
            raise validation("diagrams", "none of these diagrams is in the proposal")
        # Applied or failed: the job says which, as for any other end.
        return await self.get_owned(job_id, principal)

    async def _requirements(self, request: CreateJobRequest, prompt: str) -> tuple[str, RequirementsSource]:
        """The requirements text the prompts need. An edit names its own, or borrows those of the project's last
        successful generate, or — for a diagram drawn by hand — falls back to the instruction."""

        if request.task is not JobTask.EDIT:
            return prompt, RequirementsSource.PROMPT
        if request.requirements is not None:
            text = clean_prompt(request.requirements, self._settings.max_prompt_chars, "requirements")
            return text, RequirementsSource.REQUEST
        previous = await self._repo.latest_generate_prompt(request.project_id)
        if previous:
            return previous, RequirementsSource.PREVIOUS_JOB
        return prompt, RequirementsSource.INSTRUCTION
