"""Stand-in pipeline: goes through the stages a real job reports, without calling a model or the collaboration
service. Selected with AI_PIPELINE=stub, for end-to-end runs that must not depend on a model."""

from __future__ import annotations

import asyncio
from collections.abc import Collection
from dataclasses import dataclass
from typing import Any

from app.db.repository import StepRecord
from app.domain.job import DIAGRAM_ORDER, DiagramType, ErrorCode, JobTask, Stage, StepOutcome
from app.pipeline.base import JobContext, PipelineFailed, PipelineResult, Proposal

STUB_MODEL = "stub"


def _stub_lint_error(diagram: DiagramType) -> dict[str, Any]:
    return {"code": "stub", "path": diagram, "message": "stub lint error"}


def _step(step: str, attempt: int, errors: list[dict[str, Any]]) -> StepRecord:
    outcome = StepOutcome.REPAIR if errors else StepOutcome.ACCEPTED
    return StepRecord(
        step=step, attempt=attempt, model=STUB_MODEL, requested_model=STUB_MODEL, outcome=outcome, lint_errors=errors
    )


def stub_changes(diagrams: Collection[DiagramType]) -> list[dict[str, Any]]:
    """One added element per diagram, in the collaboration service's change-set shape."""

    return [
        {
            "op": "added",
            "diagram": d,
            "diagramId": f"stub-{d}",
            "kind": "actor" if d == "usecase" else "class",
            "ref": "a1" if d == "usecase" else "c1",
            "name": "Stub",
        }
        for d in DIAGRAM_ORDER
        if d in diagrams
    ]


@dataclass(frozen=True)
class StubPlan:
    diagrams: tuple[DiagramType, ...]
    # Rebuilt from a proposal: apply then reports the change set the proposal showed.
    reviewed: bool = False


class StubPipeline:
    def __init__(
        self,
        *,
        delay_s: float = 0.0,
        repair_on: Collection[DiagramType] = (),
        fail_on: DiagramType | None = None,
        edit_diagram: DiagramType = "usecase",
    ) -> None:
        self._delay_s = delay_s
        self._repair_on = frozenset(repair_on)
        self._fail_on = fail_on
        # An edit learns its diagram type from the live document in the real pipeline; the stub assumes one.
        self._edit_diagram = edit_diagram

    async def prepare(self, ctx: JobContext) -> StubPlan:
        job = ctx.job
        if job.task is JobTask.EDIT:
            diagrams: tuple[DiagramType, ...] = (self._edit_diagram,)
        else:
            diagrams = tuple(d for d in DIAGRAM_ORDER if d in job.targets)
        step_name = {d: ("edit" if job.task is JobTask.EDIT else d) for d in diagrams}

        for diagram in diagrams:
            await ctx.stage(Stage.generating(diagram))
            await self._pause()
            errors = [_stub_lint_error(diagram)] if diagram in self._repair_on or diagram == self._fail_on else []
            await ctx.record_step(_step(step_name[diagram], 0, errors))
            if diagram == self._fail_on:
                raise PipelineFailed(ErrorCode.LINT_UNRECOVERABLE, f"{diagram} diagram failed lint", errors)
            if diagram in self._repair_on:
                await ctx.stage(Stage.REPAIRING, step=diagram, attempt=1, lintErrors=errors)
                await self._pause()
                await ctx.record_step(_step(step_name[diagram], 1, []))
        return StubPlan(diagrams)

    async def apply(self, ctx: JobContext, prepared: StubPlan) -> PipelineResult:
        await self._pause()
        return PipelineResult(snapshot_id=None, change_set=stub_changes(prepared.diagrams) if prepared.reviewed else [])

    async def propose(self, ctx: JobContext, prepared: StubPlan) -> Proposal:
        await self._pause()
        return Proposal(
            plan={"diagrams": list(prepared.diagrams)},
            change_set=stub_changes(prepared.diagrams),
            diagrams=[{"type": d, "diagramId": f"stub-{d}"} for d in prepared.diagrams],
        )

    def restore(self, plan: dict[str, Any], diagrams: Collection[str] | None) -> StubPlan:
        return StubPlan(tuple(d for d in plan["diagrams"] if diagrams is None or d in diagrams), reviewed=True)

    async def _pause(self) -> None:
        # Yield to the event loop even without a delay, so a cancel can land between stages.
        await asyncio.sleep(self._delay_s)
