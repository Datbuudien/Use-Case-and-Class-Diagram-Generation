"""The real pipeline: model calls through LiteLLM, strict acceptance, deterministic fixes, uml_schema lint, repair,
then one apply through the collaboration service.

Every prompt is built by uml_schema.prompts — the builders training and evaluation used — and every answer must be
one complete diagram. The collaboration service decides layout, takes the before-AI snapshot, records the AI batch and
computes the change set; that change set is stored and shown as it is. No model is ever asked to describe a change.

An edit message that asks for several changes runs as steps chained in memory (edit_split): the writer splits it, the
edit task runs once per step on the diagram the step before produced, and the final diagram goes to one review and one
apply.
"""

from __future__ import annotations

import logging
from collections.abc import Collection
from dataclasses import dataclass, field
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
from app.domain import prompt_text
from app.domain.job import DIAGRAM_ORDER, DiagramType, EditStepStatus, ErrorCode, JobTask, Stage, StepOutcome
from app.pipeline import edit_split, output_gate
from app.pipeline.base import JobContext, PipelineFailed, PipelineResult, Proposal
from app.pipeline.validate import TooLarge, Verdict, judge, unchanged
from app.usage.meter import Meter
from app.usage.quota import QuotaExceeded
from app.writer.output import InvalidAnswer

log = logging.getLogger(__name__)

Messages = list[dict[str, str]]


@dataclass(frozen=True)
class Produced:
    diagram: dict[str, Any]
    # Mild lint errors it is applied with (validate.MILD_LINT_CODES); empty when it passed the lint.
    warnings: list[dict[str, Any]]

    def accepted_lint(self) -> list[str] | None:
        """The codes the collaboration service is asked to accept, or None when there is nothing to accept."""

        return sorted({str(e["code"]) for e in self.warnings}) or None


@dataclass(frozen=True)
class ApplyPlan:
    diagrams: list[ApplyDiagram]
    # Edit: the export the model worked from. Apply goes ahead only while the live diagram still equals it.
    baseline: ExportedDiagram | None = None
    warnings: list[dict[str, Any]] = field(default_factory=list)
    # Edit split into steps: `[{"index", "text", "status"}]`, what the review shows above the change set.
    edit_steps: list[dict[str, Any]] | None = None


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
        splitter: LiteLLMClient | None = None,
        store_raw_prompt: bool = False,
    ) -> None:
        self._llm = llm
        self._collab = collab
        self._max_repair_rounds = max_repair_rounds
        self._autofix = autofix
        self._max_output_bytes = max_output_bytes
        self._meter = meter
        # The requirements writer's client (alias uml-writer), which splits an edit message asking for several
        # changes into steps; None turns splitting off (AI_EDIT_SPLIT=false).
        self._splitter = splitter
        self._store_raw_prompt = store_raw_prompt

    # --- prepare -------------------------------------------------------------------------------------------------

    async def prepare(self, ctx: JobContext) -> ApplyPlan:
        if ctx.job.task is JobTask.EDIT:
            return await self._prepare_edit(ctx)
        return await self._prepare_generate(ctx)

    async def _prepare_generate(self, ctx: JobContext) -> ApplyPlan:
        job = ctx.job
        await self._check_named_diagrams(ctx)
        requirements = job.requirements or job.prompt
        produced: dict[DiagramType, Produced] = {}
        if "usecase" in job.targets:
            await ctx.stage(Stage.GENERATING_USECASE)
            produced["usecase"] = await self._diagram(
                ctx, "usecase", "usecase", build_usecase_messages(requirements), requirements, generated=True
            )
        if "class" in job.targets:
            generated_usecase = produced.get("usecase")
            usecase = generated_usecase.diagram if generated_usecase else await self._usecase_context(ctx, requirements)
            await ctx.stage(Stage.GENERATING_CLASS)
            produced["class"] = await self._diagram(
                ctx, "class", "class", build_class_messages(requirements, usecase), requirements, generated=True
            )
        kinds = [kind for kind in DIAGRAM_ORDER if kind in job.targets]
        return ApplyPlan(
            [
                ApplyDiagram(
                    diagram_id=job.diagram_ids.get(kind),
                    type=kind,
                    ir=produced[kind].diagram,
                    mode="replace",
                    accepted_lint=produced[kind].accepted_lint(),
                )
                for kind in kinds
            ],
            warnings=[warning for kind in kinds for warning in produced[kind].warnings],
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
        one, otherwise one generated for the purpose and not applied. The empty diagram every new project starts
        with is lint-clean but counts as none: the model never saw an empty one in training and fails on it."""

        exported = await self._export(ctx, diagram_type="usecase")
        if exported is not None and exported.ir.get("useCases"):
            try:
                if judge("usecase", exported.ir, autofix_enabled=False).ok:
                    return exported.ir
            except TooLarge:
                pass
        await ctx.stage(Stage.GENERATING_USECASE)
        context = await self._diagram(
            ctx, "usecase", "usecase", build_usecase_messages(requirements), requirements, generated=True
        )
        return context.diagram

    async def _prepare_edit(self, ctx: JobContext) -> ApplyPlan:
        job = ctx.job
        exported = await self._export(ctx, diagram_id=job.diagram_id)
        if exported is None:
            raise PipelineFailed(ErrorCode.DIAGRAM_NOT_FOUND, "the diagram to edit is not in this project")
        kind = exported.diagram_type
        await ctx.stage(Stage.generating(kind))
        requirements = job.requirements or job.prompt
        steps = await self._split(ctx)
        edit_steps: list[dict[str, Any]] | None = None
        if len(steps) == 1:
            edited = await self._edit(ctx, kind, requirements, exported.ir, steps[0])
            if unchanged(kind, edited.diagram, exported.ir):
                # Applying it would write nothing yet report success with an empty change set (and take a snapshot).
                raise PipelineFailed(
                    ErrorCode.NO_CHANGE, "the model gave back the diagram unchanged; nothing was written"
                )
        else:
            edited, edit_steps = await self._edit_in_steps(ctx, kind, requirements, exported.ir, steps)
        return ApplyPlan(
            [
                ApplyDiagram(
                    diagram_id=exported.diagram_id,
                    type=kind,
                    ir=edited.diagram,
                    # The export's own mapping, untouched: elements that kept their id keep their canvas key, members
                    # and position, and only what the edit added or changed is written and marked.
                    id_to_key=exported.id_to_key,
                    mode="merge",
                    accepted_lint=edited.accepted_lint(),
                )
            ],
            # Compared with the live diagram on apply: a split edit, too, is checked against the diagram it started
            # from, not against any intermediate step.
            baseline=exported,
            warnings=edited.warnings,
            edit_steps=edit_steps,
        )

    async def _edit(
        self,
        ctx: JobContext,
        kind: DiagramType,
        requirements: str,
        current: dict[str, Any],
        instruction: str,
        progress: dict[str, Any] | None = None,
    ) -> Produced:
        """One run of the fine-tuned edit task — uml_schema's edit prompt, unchanged — on `current`."""

        try:
            messages = build_edit_messages(requirements, current, instruction)
        except (TypeError, ValueError) as error:
            raise PipelineFailed(ErrorCode.INTERNAL, "the current diagram cannot be put into an edit prompt") from error
        return await self._diagram(
            ctx, kind, "edit", messages, requirements, generated=False, current=current, progress=progress
        )

    async def _edit_in_steps(
        self, ctx: JobContext, kind: DiagramType, requirements: str, original: dict[str, Any], steps: list[str]
    ) -> tuple[Produced, list[dict[str, Any]]]:
        """Runs the steps one after another in memory, each on the diagram the step before produced. A step that
        changes nothing is recorded and skipped; a step that fails stops the chain, naming the step, before anything
        is proposed or written."""

        total = len(steps)
        stored = [prompt_text.for_storage(step, store_raw=self._store_raw_prompt).text for step in steps]
        records: list[dict[str, Any]] = [
            {"index": n, "text": text, "status": EditStepStatus.PENDING.value} for n, text in enumerate(stored, 1)
        ]
        await ctx.record_edit_steps(records)
        current: Produced | None = None
        for n, (step, record) in enumerate(zip(steps, records, strict=True), 1):
            ref = {"index": n, "total": total, "text": record["text"]}
            record["status"] = EditStepStatus.RUNNING.value
            await ctx.record_edit_steps(records)
            await ctx.stage(Stage.generating(kind), editStep=ref)
            base = current.diagram if current is not None else original
            try:
                edited = await self._edit(ctx, kind, requirements, base, step, progress={"editStep": ref})
            except PipelineFailed as failure:
                record["status"] = EditStepStatus.FAILED.value
                await ctx.record_edit_steps(records)
                log.info("Job %s: edit step %d/%d failed (%s)", ctx.job.id, n, total, failure.code.value)
                raise failure.in_step(ref) from failure
            if unchanged(kind, edited.diagram, base):
                record["status"] = EditStepStatus.UNCHANGED.value
            else:
                record["status"] = EditStepStatus.CHANGED.value
                current = edited
            await ctx.record_edit_steps(records)
            log.info("Job %s: edit step %d/%d %s", ctx.job.id, n, total, record["status"])
        # None of the steps changed anything, or the steps undid each other.
        if current is None or unchanged(kind, current.diagram, original):
            raise PipelineFailed(
                ErrorCode.NO_CHANGE, f"none of the {total} steps changed the diagram; nothing was written"
            )
        return current, records

    async def _split(self, ctx: JobContext) -> list[str]:
        """The edit instruction as steps: the message as it is unless the rule sees several instructions in it and
        the writer splits it into two or more. Never fails the job but for the quota, checked as before every call."""

        job = ctx.job
        if self._splitter is None or not edit_split.looks_multi(job.prompt):
            return [job.prompt]
        splitter = self._splitter
        messages = edit_split.split_messages(job.prompt)
        for bypass_cache in (False, True):
            try:
                await self._meter.check(job)
            except QuotaExceeded as error:
                raise PipelineFailed(ErrorCode.QUOTA_EXCEEDED, "the daily AI token quota is used up") from error
            try:
                completion = await splitter.complete(messages, bypass_cache=bypass_cache)
            except ModelCallFailed as failure:
                await self._step(
                    ctx,
                    StepRecord(
                        step=edit_split.SPLIT_STEP,
                        attempt=0,
                        model=splitter.alias,
                        requested_model=splitter.alias,
                        outcome=(StepOutcome.TIMEOUT if failure.timeout else StepOutcome.ERROR).value,
                        error_code="timeout" if failure.timeout else "model-error",
                        latency_ms=failure.latency_ms,
                    ),
                )
                log.warning("Job %s: the edit split call failed (%s); one step", job.id, failure.reason)
                return [job.prompt]
            try:
                steps = edit_split.parse_steps(completion.content)
            except InvalidAnswer as refusal:
                # Attempt 0 both times, like a re-asked diagram answer: attempt > 0 means a repair round (lint).
                await self._record(
                    ctx,
                    edit_split.SPLIT_STEP,
                    0,
                    completion,
                    StepOutcome.REJECTED,
                    error_code=refusal.code,
                    errors=[{"code": refusal.code, "path": "", "message": str(refusal)}],
                )
                log.info("Job %s: edit split answer refused (%s)", job.id, refusal)
                messages = edit_split.split_retry(messages, completion.content, str(refusal))
                continue
            await self._record(ctx, edit_split.SPLIT_STEP, 0, completion, StepOutcome.ACCEPTED)
            log.info("Job %s: edit message split into %d step(s)", job.id, len(steps))
            # One step: the user's own words, exactly as an unsplit edit sends them.
            return steps if len(steps) > 1 else [job.prompt]
        log.warning("Job %s: no usable edit split answer, twice; one step", job.id)
        return [job.prompt]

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
        progress: dict[str, Any] | None = None,
    ) -> Produced:
        """One diagram: first answer, then up to max_repair_rounds repairs, each fed uml_schema's own errors.

        Repair stops early when a round gives back the diagram of the round before: asking again with the same errors
        would get the same answer again. When repair stops with only mild lint errors left, the diagram is used and
        those errors become the job's warnings; any other error fails the job. `progress` is added to the `repairing`
        events (the step of a split edit)."""

        attempt = 0
        previous: str | None = None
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
                return Produced(verdict.canonical, [])
            fingerprint = verdict.fingerprint()
            repeated = fingerprint == previous
            if repeated or attempt >= self._max_repair_rounds:
                if verdict.mild:
                    outcome = StepOutcome.ACCEPTED_WITH_WARNINGS
                    await self._record(ctx, step, attempt, completion, outcome, verdict=verdict)
                    assert verdict.canonical is not None
                    return Produced(verdict.canonical, verdict.errors)
                await self._record(ctx, step, attempt, completion, StepOutcome.REPAIR, verdict=verdict)
                why = (
                    f"repair round {attempt} gave back the same diagram"
                    if repeated
                    else f"after {attempt} repair round(s)"
                )
                raise PipelineFailed(
                    ErrorCode.LINT_UNRECOVERABLE, f"the {kind} diagram still has errors: {why}", verdict.errors
                )
            await self._record(ctx, step, attempt, completion, StepOutcome.REPAIR, verdict=verdict)
            previous = fingerprint
            attempt += 1
            await ctx.stage(Stage.REPAIRING, step=kind, attempt=attempt, lintErrors=verdict.errors, **(progress or {}))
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
        except (ApplyRejected, CollabUnavailable) as error:
            raise _refused(error) from error
        log.info(
            "Job %s applied: snapshot=%s batch=%s changes=%d",
            job.id,
            applied.snapshot_id,
            applied.batch_id,
            len(applied.change_set),
        )
        # The change set is the collaboration service's, computed once from the IR before and after the write; it is
        # passed on as it is, never recomputed here and never asked of the model.
        # A generate into "the first diagram of its kind" learns the diagram's id only from the answer.
        applied_ids = {diagram.type: diagram.diagram_id for diagram in applied.diagrams}
        final_ir = [
            {"diagramId": applied_ids.get(d.type, d.diagram_id), "type": d.type, "ir": d.ir} for d in prepared.diagrams
        ]
        return PipelineResult(
            snapshot_id=applied.snapshot_id,
            change_set=applied.change_set,
            warnings=prepared.warnings,
            final_ir=final_ir,
        )

    # --- review ----------------------------------------------------------------------------------------------------

    async def propose(self, ctx: JobContext, prepared: ApplyPlan) -> Proposal:
        """The change set of the apply the person is asked to approve, from the collaboration service's dry run."""

        job = ctx.job
        request = ApplyRequest(job_id=job.id, user_id=job.user_id, diagrams=prepared.diagrams)
        try:
            preview = await self._collab.preview(job.project_id, request)
        except (ApplyRejected, CollabUnavailable) as error:
            raise _refused(error) from error
        plan = {
            "diagrams": [d.model_dump(mode="json", by_alias=True, exclude_none=True) for d in prepared.diagrams],
            "baseline": prepared.baseline.model_dump(mode="json", by_alias=True) if prepared.baseline else None,
            "warnings": prepared.warnings,
        }
        return Proposal(
            plan=plan,
            change_set=preview.change_set,
            diagrams=[d.model_dump(mode="json", by_alias=True) for d in preview.diagrams],
            edit_steps=prepared.edit_steps,
        )

    def restore(self, plan: dict[str, Any], diagrams: Collection[str] | None) -> ApplyPlan:
        kept = [ApplyDiagram.model_validate(d) for d in plan["diagrams"] if diagrams is None or d["type"] in diagrams]
        baseline = ExportedDiagram.model_validate(plan["baseline"]) if plan.get("baseline") else None
        # A warning belongs to the diagram its path starts with (`usecase.…` / `class.…`); one with neither is kept.
        keep = {None, *(d.type for d in kept)}
        warnings = [w for w in plan.get("warnings", []) if _diagram_of(w) in keep]
        return ApplyPlan(kept, baseline, warnings)


def _refused(error: ApplyRejected | CollabUnavailable) -> PipelineFailed:
    """The job's failure for a refused or unanswered apply (or preview of one). A 422 is the collaboration service's
    lint refusing the IR: nothing was written, no snapshot taken."""

    if isinstance(error, CollabUnavailable):
        return PipelineFailed(ErrorCode.APPLY_FAILED, "the collaboration service is not available")
    return PipelineFailed(
        ErrorCode.DIAGRAM_NOT_FOUND if error.status == 404 else ErrorCode.APPLY_FAILED,
        error.message or f"the collaboration service refused the change ({error.code})",
        error.issues if error.status == 422 else None,
    )


def _diagram_of(warning: dict[str, Any]) -> str | None:
    head = str(warning.get("path", "")).split(".")[0]
    return head if head in ("usecase", "class") else None
