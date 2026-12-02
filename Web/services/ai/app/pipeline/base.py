"""What a pipeline gets to work with and what it hands back. The worker owns the job's status; a pipeline only
reports progress, records model calls and returns what the collaboration service answered on apply.

A pipeline works in two phases. `prepare` does everything that may be cancelled or time out — model calls, parsing,
repair — and ends with the diagrams to write. `apply` writes them through the collaboration service; once it has
begun the job can no longer be cancelled, because the document may already have changed.
"""

from __future__ import annotations

import copy
from collections.abc import Collection
from dataclasses import dataclass, field
from typing import Any, Protocol
from uuid import UUID

from app.db.repository import JobRepository, StepRecord
from app.domain.job import DiagramType, ErrorCode, JobTask, Stage
from app.jobs.bus import EventBus


@dataclass(frozen=True)
class JobInput:
    id: UUID
    project_id: UUID
    user_id: UUID
    task: JobTask
    targets: tuple[DiagramType, ...]
    diagram_id: str | None
    language: str
    # The prompt as the user wrote it (after control-character cleanup) — not the stored, masked copy. For an edit
    # this is the instruction.
    prompt: str
    # What the diagram must answer: the prompt itself for a generate, resolved at creation for an edit.
    requirements: str = ""
    # Generate: the diagram each kind is written into; a kind without one goes to the first of its kind.
    diagram_ids: dict[str, str] = field(default_factory=dict)
    # Stop at stage review with a proposal instead of writing (see Pipeline.propose).
    review: bool = False


@dataclass(frozen=True)
class PipelineResult:
    snapshot_id: UUID | None
    # The change set computed by the collaboration service on apply, stored verbatim.
    change_set: list[dict[str, Any]] = field(default_factory=list)
    # Mild lint errors the diagrams were applied with (see validate.MILD_LINT_CODES).
    warnings: list[dict[str, Any]] = field(default_factory=list)
    # The diagrams as applied, `{"diagramId", "type", "ir"}` each, kept for analysis (export_jobs); never sent back.
    final_ir: list[dict[str, Any]] = field(default_factory=list)


class PipelineFailed(Exception):
    def __init__(
        self,
        code: ErrorCode,
        message: str,
        lint_errors: list[dict[str, Any]] | None = None,
        *,
        step: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.lint_errors = lint_errors
        # Step `{"index", "total", "text"}` of a split edit this failure happened in (domain.job.EditStepRef).
        self.step = step

    def in_step(self, step: dict[str, Any]) -> PipelineFailed:
        """The same failure, named as happening in one step of a split edit."""

        message = f"step {step['index']} of {step['total']}: {self.message}"
        return PipelineFailed(self.code, message, self.lint_errors, step=step)

    def as_error(self) -> dict[str, Any]:
        error: dict[str, Any] = {"code": self.code.value, "message": self.message}
        if self.lint_errors is not None:
            error["lintErrors"] = self.lint_errors
        if self.step is not None:
            error["step"] = self.step
        return error


class JobContext:
    def __init__(self, job: JobInput, repo: JobRepository, bus: EventBus) -> None:
        self.job = job
        self._repo = repo
        self._bus = bus

    async def stage(self, stage: Stage, **data: Any) -> None:
        if stage.terminal:
            raise ValueError("terminal stages are reported by the worker")
        # A job cancelled a moment ago is no longer `running`: its stage is not written and not announced.
        if await self._repo.set_stage(self.job.id, stage):
            self._bus.publish(self.job.id, stage, **data)

    async def record_step(self, step: StepRecord) -> None:
        await self._repo.add_step(self.job.id, step)

    async def record_edit_steps(self, steps: list[dict[str, Any]]) -> None:
        """The steps of a split edit with what became of each so far (job detail `editSteps`)."""

        await self._repo.set_edit_steps(self.job.id, copy.deepcopy(steps))


class Pipeline(Protocol):
    async def prepare(self, ctx: JobContext) -> Any:
        """Produce what `apply` writes; may be cancelled at any await."""
        ...

    async def apply(self, ctx: JobContext, prepared: Any) -> PipelineResult:
        """Write it; never cancelled by the user once started."""
        ...

    async def propose(self, ctx: JobContext, prepared: Any) -> Proposal:
        """For a job asked with `review`: what apply would change, without writing anything."""
        ...

    def restore(self, plan: dict[str, Any], diagrams: Collection[str] | None) -> Any:
        """The prepared value back from a stored proposal's plan, keeping only `diagrams` when given."""
        ...


@dataclass(frozen=True)
class Proposal:
    # JSON form of what `prepare` returned, enough for `restore` to rebuild it after a restart.
    plan: dict[str, Any]
    # The collaboration service's change set, computed on a copy of the document.
    change_set: list[dict[str, Any]]
    # `[{"type", "diagramId"}]`, diagramId null when apply would create the diagram.
    diagrams: list[dict[str, Any]]
    # The steps of a split edit, `[{"index", "text", "status"}]`, shown above the change set; None otherwise.
    edit_steps: list[dict[str, Any]] | None = None
