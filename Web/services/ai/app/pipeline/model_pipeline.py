"""The real pipeline: model calls through LiteLLM, strict acceptance, deterministic fixes, uml_schema lint, repair,
then one apply through the collaboration service.

Every prompt is built by uml_schema.prompts — the builders training and evaluation used — and every answer must be
one complete diagram. The collaboration service decides layout, takes the before-AI snapshot, records the AI batch and
computes the change set; that change set is stored and shown as it is. No model is ever asked to describe a change.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from uml_schema.prompts import (
    build_class_messages,
    build_edit_messages,
    build_repair_messages,
    build_usecase_messages,
)

from app.clients.collab import (
    ApplyDiagram,
    ApplyRejected,
    ApplyRequest,
    CollabClient,
    CollabUnavailable,
    ExportedDiagram,
)
from app.clients.litellm import Completion, LiteLLMClient, ModelCallFailed
from app.db.repository import StepRecord
from app.domain.job import DIAGRAM_ORDER, DiagramType, ErrorCode, JobTask, Stage, StepOutcome
from app.pipeline import output_gate
from app.pipeline.base import JobContext, PipelineFailed, PipelineResult
from app.pipeline.validate import TooLarge, Verdict, judge
from app.usage.meter import Meter
from app.usage.quota import QuotaExceeded

log = logging.getLogger(__name__)

Messages = list[dict[str, str]]


@dataclass(frozen=True)
class ApplyPlan:
    diagrams: list[ApplyDiagram]
    # Edit: the export the model worked from. Apply goes ahead only while the live diagram still equals it.
    baseline: ExportedDiagram | None = None


class ModelPipeline:
    def __init__(
        self,
        llm: LiteLLMClient,
        collab: CollabClient,
        *,
        max_repair_rounds: int,
        autofix: bool,
        max_output_bytes: int,
        meter: Meter,
    ) -> None:
        self._llm = llm
        self._collab = collab
        self._max_repair_rounds = max_repair_rounds
        self._autofix = autofix
        self._max_output_bytes = max_output_bytes
        self._meter = meter

    # --- prepare -------------------------------------------------------------------------------------------------

    async def prepare(self, ctx: JobContext) -> ApplyPlan:
        if ctx.job.task is JobTask.EDIT:
            return await self._prepare_edit(ctx)
        return await self._prepare_generate(ctx)

    async def _prepare_generate(self, ctx: JobContext) -> ApplyPlan:
        job = ctx.job
        await self._check_named_diagrams(ctx)
        requirements = job.requirements or job.prompt
        produced: dict[DiagramType, dict[str, Any]] = {}
        if "usecase" in job.targets:
            await ctx.stage(Stage.GENERATING_USECASE)
            produced["usecase"] = await self._diagram(
                ctx, "usecase", "usecase", build_usecase_messages(requirements), requirements, generated=True
            )
        if "class" in job.targets:
            usecase = produced.get("usecase") or await self._usecase_context(ctx, requirements)
            await ctx.stage(Stage.GENERATING_CLASS)
            produced["class"] = await self._diagram(
                ctx, "class", "class", build_class_messages(requirements, usecase), requirements, generated=True
            )
        return ApplyPlan(
            [
                ApplyDiagram(diagram_id=job.diagram_ids.get(kind), type=kind, ir=produced[kind], mode="replace")
                for kind in DIAGRAM_ORDER
                if kind in job.targets
            ]
        )

    async def _check_named_diagrams(self, ctx: JobContext) -> None:
        """Each diagram named in diagramIds exists and is of its kind — checked before any model call. Applying a
        class diagram into a use case diagram would fail half way through the collaboration service's write, after
        the first diagram of the request was already written."""

        for kind, diagram_id in ctx.job.diagram_ids.items():
            exported = await self._export(ctx, diagram_id=diagram_id)
            if exported is None:
                raise PipelineFailed(ErrorCode.DIAGRAM_NOT_FOUND, f"the {kind} diagram to write into does not exist")
            if exported.diagram_type != kind:
                raise PipelineFailed(
                    ErrorCode.WRONG_DIAGRAM_TYPE,
                    f"diagram {diagram_id} is a {exported.diagram_type} diagram, not {kind}",
                )

    async def _usecase_context(self, ctx: JobContext, requirements: str) -> dict[str, Any]:
        """A class diagram is generated with a use case diagram in context: the project's own when it has a valid
        one, otherwise one generated for the purpose and not applied."""

        exported = await self._export(ctx, diagram_type="usecase")
        if exported is not None:
            try:
                if judge("usecase", exported.ir, autofix_enabled=False).ok:
                    return exported.ir
            except TooLarge:
                pass
        await ctx.stage(Stage.GENERATING_USECASE)
        return await self._diagram(
            ctx, "usecase", "usecase", build_usecase_messages(requirements), requirements, generated=True
        )

    async def _prepare_edit(self, ctx: JobContext) -> ApplyPlan:
        job = ctx.job
        exported = await self._export(ctx, diagram_id=job.diagram_id)
        if exported is None:
            raise PipelineFailed(ErrorCode.DIAGRAM_NOT_FOUND, "the diagram to edit is not in this project")
        kind = exported.diagram_type
        await ctx.stage(Stage.generating(kind))
        try:
            messages = build_edit_messages(job.requirements or job.prompt, exported.ir, job.prompt)
        except (TypeError, ValueError) as error:
            raise PipelineFailed(ErrorCode.INTERNAL, "the current diagram cannot be put into an edit prompt") from error
        edited = await self._diagram(
            ctx, kind, "edit", messages, job.requirements or job.prompt, generated=False, current=exported.ir
        )
        return ApplyPlan(
            [
                ApplyDiagram(
                    diagram_id=exported.diagram_id,
                    type=kind,
                    ir=edited,
                    # Elements that kept their id keep their canvas key, and with it their position.
                    id_to_key=exported.id_to_key,
                    mode="replace",
                )
            ],
            baseline=exported,
        )

    async def _diagram(
        self,
        ctx: JobContext,
        kind: DiagramType,
        step: str,
        messages: Messages,
        requirements: str,
        *,
        generated: bool,
        current: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """One diagram: first answer, then up to max_repair_rounds repairs, each fed uml_schema's own errors."""

        attempt = 0
        while True:
            completion, value = await self._answer(ctx, step, attempt, messages)
            try:
                verdict = judge(
                    kind,
                    value,
                    autofix_enabled=self._autofix,
                    # uml_schema's id normalisation is for freshly generated diagrams only.
                    normalize_ids=generated and attempt == 0,
                    current=current,
                )
            except TooLarge as error:
                await self._record(ctx, step, attempt, completion, StepOutcome.TOO_LARGE, error_code="too-large")
                raise PipelineFailed(ErrorCode.TOO_LARGE, str(error)) from error
            if verdict.ok:
                await self._record(ctx, step, attempt, completion, StepOutcome.ACCEPTED, verdict=verdict)
                assert verdict.canonical is not None
                return verdict.canonical
            await self._record(ctx, step, attempt, completion, StepOutcome.REPAIR, verdict=verdict)
            if attempt >= self._max_repair_rounds:
                raise PipelineFailed(
                    ErrorCode.LINT_UNRECOVERABLE,
                    f"the {kind} diagram still has errors after {attempt} repair round(s)",
                    verdict.errors,
                )
            attempt += 1
            await ctx.stage(Stage.REPAIRING, step=kind, attempt=attempt, lintErrors=verdict.errors)
            messages = self._repair_messages(requirements, verdict)

    @staticmethod
    def _repair_messages(requirements: str, verdict: Verdict) -> Messages:
        try:
            return list(build_repair_messages(requirements, verdict.value, verdict.errors))  # type: ignore[arg-type]
        except (TypeError, ValueError) as error:
            # The answer is too far from either diagram kind for the repair prompt to say which one it is.
            raise PipelineFailed(
                ErrorCode.INVALID_OUTPUT, "the model answer is not a diagram of the expected kind", verdict.errors
            ) from error

    async def _answer(
        self, ctx: JobContext, step: str, attempt: int, messages: Messages
    ) -> tuple[Completion, dict[str, Any]]:
        """A model answer that is exactly one JSON object. One that is not (prose, fence, envelope, broken JSON) is
        asked for once more, past LiteLLM's response cache — the cached answer is the one that was refused."""

        rejection: output_gate.OutputRejected | None = None
        for bypass_cache in (False, True):
            completion = await self._complete(ctx, step, attempt, messages, bypass_cache=bypass_cache)
            try:
                return completion, output_gate.accept(completion.content, max_bytes=self._max_output_bytes)
            except output_gate.OutputRejected as rejected:
                rejection = rejected
                await self._record(
                    ctx,
                    step,
                    attempt,
                    completion,
                    StepOutcome.REJECTED,
                    error_code=rejected.code,
                    errors=rejected.errors,
                )
        assert rejection is not None
        raise PipelineFailed(
            ErrorCode.INVALID_OUTPUT,
            f"the model did not answer with one diagram JSON object ({rejection.code})",
            rejection.errors,
        )

    async def _complete(
        self, ctx: JobContext, step: str, attempt: int, messages: Messages, *, bypass_cache: bool
    ) -> Completion:
        try:
            # Checked before every call, not only when the job was created: a long job can use the rest of the day.
            await self._meter.check(ctx.job)
        except QuotaExceeded as error:
            raise PipelineFailed(ErrorCode.QUOTA_EXCEEDED, "the daily AI token quota is used up") from error
        try:
            return await self._llm.complete(messages, bypass_cache=bypass_cache)
        except ModelCallFailed as failure:
            outcome = StepOutcome.TIMEOUT if failure.timeout else StepOutcome.ERROR
            await self._step(
                ctx,
                StepRecord(
                    step=step,
                    attempt=attempt,
                    model=self._llm.alias,
                    requested_model=self._llm.alias,
                    outcome=outcome.value,
                    error_code="timeout" if failure.timeout else "model-error",
                    latency_ms=failure.latency_ms,
                ),
            )
            code = ErrorCode.MODEL_TIMEOUT if failure.timeout else ErrorCode.MODEL_ERROR
            raise PipelineFailed(code, failure.reason) from failure

    async def _step(self, ctx: JobContext, record: StepRecord) -> None:
        """Every model call: one row in ai.job_steps, one quota charge unless cached, one usage event."""

        await ctx.record_step(record)
        await self._meter.record(ctx.job, record)

    async def _record(
        self,
        ctx: JobContext,
        step: str,
        attempt: int,
        completion: Completion,
        outcome: StepOutcome,
        *,
        verdict: Verdict | None = None,
        error_code: str | None = None,
        errors: list[dict[str, Any]] | None = None,
    ) -> None:
        await self._step(
            ctx,
            StepRecord(
                step=step,
                attempt=attempt,
                model=completion.model,
                requested_model=completion.requested_model,
                outcome=outcome.value,
                error_code=error_code,
                tokens_in=completion.tokens_in,
                tokens_out=completion.tokens_out,
                latency_ms=completion.latency_ms,
                lint_errors=verdict.errors if verdict else (errors or []),
                fixes=verdict.fixes if verdict else [],
                cache_hit=completion.cache_hit,
                cost_usd=completion.cost_usd,
                fallback=completion.fallback,
            ),
        )

    async def _export(
        self, ctx: JobContext, *, diagram_id: str | None = None, diagram_type: DiagramType | None = None
    ) -> ExportedDiagram | None:
        try:
            return await self._collab.export(ctx.job.project_id, diagram_id=diagram_id, diagram_type=diagram_type)
        except CollabUnavailable as error:
            raise PipelineFailed(ErrorCode.COLLAB_UNAVAILABLE, "the collaboration service is not available") from error

    # --- apply ---------------------------------------------------------------------------------------------------

    async def apply(self, ctx: JobContext, prepared: ApplyPlan) -> PipelineResult:
        job = ctx.job
        baseline = prepared.baseline
        if baseline is not None:
            live = await self._export(ctx, diagram_id=baseline.diagram_id)
            if live is None or live.ir != baseline.ir or live.id_to_key != baseline.id_to_key:
                # Replacing the diagram with an edit of an older copy would undo whatever was changed meanwhile.
                raise PipelineFailed(
                    ErrorCode.DOCUMENT_CHANGED, "the diagram was changed while the AI worked on it; run the edit again"
                )
        request = ApplyRequest(job_id=job.id, user_id=job.user_id, diagrams=prepared.diagrams)
        try:
            applied = await self._collab.apply(job.project_id, request)
        except ApplyRejected as rejected:
            # 422: the collaboration service's lint refused the IR — nothing was written, no snapshot taken.
            raise PipelineFailed(
                ErrorCode.DIAGRAM_NOT_FOUND if rejected.status == 404 else ErrorCode.APPLY_FAILED,
                rejected.message or f"the collaboration service refused the change ({rejected.code})",
                rejected.issues if rejected.status == 422 else None,
            ) from rejected
        except CollabUnavailable as error:
            raise PipelineFailed(ErrorCode.APPLY_FAILED, "the collaboration service is not available") from error
        log.info(
            "Job %s applied: snapshot=%s batch=%s changes=%d",
            job.id,
            applied.snapshot_id,
            applied.batch_id,
            len(applied.change_set),
        )
        return PipelineResult(snapshot_id=applied.snapshot_id, change_set=applied.change_set)
