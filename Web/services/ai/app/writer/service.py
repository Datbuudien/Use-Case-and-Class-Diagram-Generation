"""Use cases behind /ai/requirements: who may ask, what the writer is asked, what is charged and recorded.

Both calls pass the same checks as starting a job (cleaned prompt, editor role, quota) and every model call is
charged to the daily quota and announced as `usage.recorded` (step `clarify` / `draft` / `draft_check`, no job).
Clarify never blocks the user: whatever goes wrong after the checks, the answer is "no questions". A draft streams; a
client that goes away cancels the model call with it.

With writer-1.1 (and AI_WRITER_CHECK on) an accepted draft gets one more call, the self-check, before `done`. Its
answer is not streamed as it comes: only when it changed the text does the client get `reset` and then the corrected
text as `delta` events. A check that fails, answers unusably or finds the quota used up leaves the first draft — it
never turns a good draft into an error.

With writer-ft-1.0 (W15.4) the draft comes from the fine-tuned writer (its own `draft_llm`, alias uml-writer-ft) and
its training prompt (app.writer.ft_prompt). It gets one attempt and no self-check: it was trained on a single turn,
so a correction turn is outside what it learned, and a greedy re-ask of the same messages repeats the same answer; the
self-check was written for writer-1.1's faults. A refused answer ends with `invalid-output`.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.api.guards import clean_prompt, require_editor, require_quota
from app.auth.jwks import Principal
from app.clients.litellm import Completion, LiteLLMClient, ModelCallFailed
from app.clients.project import ProjectClient
from app.db.repository import StepRecord
from app.domain.job import ErrorCode, StepOutcome
from app.domain.requirements import (
    ClarifyRequest,
    ClarifyResponse,
    DraftCheck,
    DraftDone,
    DraftRequest,
    DraftWarning,
    Language,
)
from app.usage.meter import Meter
from app.usage.quota import Quota
from app.writer import prompts
from app.writer.ft_prompt import WRITER_FT_VERSION, FtPrompt
from app.writer.output import (
    MAX_WORDS,
    MIN_WORDS,
    DraftStream,
    InvalidAnswer,
    clean_draft,
    draft_problem,
    judge_check,
    parse_questions,
    word_count,
)
from app.writer.prompts import WRITER_PROMPT_VERSION, WriterPromptVersion

log = logging.getLogger(__name__)

CLARIFY_STEP = "clarify"
DRAFT_STEP = "draft"
CHECK_STEP = "draft_check"
# The first answer and one more after a refusal.
ATTEMPTS = 2

# (event name, data) of the draft stream: delta, reset, done or error.
DraftEvent = tuple[str, dict[str, Any]]


@dataclass(frozen=True)
class DraftInput:
    user_id: UUID
    project_id: UUID
    language: Language
    prompt: str
    answers: tuple[prompts.QA, ...]


class WriterService:
    def __init__(
        self,
        *,
        projects: ProjectClient,
        quota: Quota,
        meter: Meter,
        clarify_llm: LiteLLMClient,
        draft_llm: LiteLLMClient,
        max_prompt_chars: int,
        prompt_version: WriterPromptVersion = WRITER_PROMPT_VERSION,
        self_check: bool = True,
        ft_prompt: FtPrompt | None = None,
    ) -> None:
        if prompt_version == WRITER_FT_VERSION and ft_prompt is None:
            raise ValueError(f"{WRITER_FT_VERSION} needs the fine-tuned writer's prompt (load_ft_prompt)")
        self._projects = projects
        self._quota = quota
        self._meter = meter
        self._clarify_llm = clarify_llm
        self._draft_llm = draft_llm
        self._max_prompt_chars = max_prompt_chars
        self._prompt_version = prompt_version
        self._ft_prompt = ft_prompt if prompt_version == WRITER_FT_VERSION else None
        # The self-check belongs to writer-1.1: writer-1.0 stays exactly what W14 measured, and the fine-tuned writer
        # is measured as trained (W15.4).
        self._self_check = self_check and prompt_version == "writer-1.1"
        self._draft_attempts = 1 if self._ft_prompt is not None else ATTEMPTS

    async def _admit(self, principal: Principal, project_id: UUID, prompt: str) -> str:
        text = clean_prompt(prompt, self._max_prompt_chars)
        await require_editor(self._projects, project_id, principal.user_id)
        await require_quota(self._quota, principal.user_id)
        return text

    async def _quota_left(self, user_id: UUID) -> bool:
        status = await self._quota.status(user_id)
        return status is None or not status.exhausted

    # --- clarify ------------------------------------------------------------------------------------------------

    async def clarify(self, principal: Principal, request: ClarifyRequest) -> ClarifyResponse:
        prompt = await self._admit(principal, request.project_id, request.prompt)
        user, project = principal.user_id, request.project_id
        messages = prompts.clarify_messages(prompt, request.language)
        for attempt in range(ATTEMPTS):
            if attempt and not await self._quota_left(user):
                break
            try:
                completion = await self._clarify_llm.complete(messages, bypass_cache=attempt > 0)
            except ModelCallFailed as failure:
                await self._record_failure(user, project, CLARIFY_STEP, attempt, self._clarify_llm, failure)
                log.warning("Clarify for project %s: model call failed (%s), no questions", project, failure.reason)
                return ClarifyResponse()
            try:
                questions = parse_questions(completion.content)
            except InvalidAnswer as refusal:
                await self._record(user, project, CLARIFY_STEP, attempt, completion, StepOutcome.REJECTED, refusal.code)
                log.info("Clarify for project %s: answer refused (%s), attempt %d", project, refusal, attempt)
                messages = prompts.clarify_retry(messages, completion.content, str(refusal))
                continue
            await self._record(user, project, CLARIFY_STEP, attempt, completion, StepOutcome.ACCEPTED)
            log.info(
                "Clarify for project %s: %d question(s), lang=%s chars=%d attempt=%d latency=%d ms",
                project,
                len(questions),
                request.language,
                len(prompt),
                attempt,
                completion.latency_ms,
            )
            return ClarifyResponse(questions=questions)
        log.warning("Clarify for project %s: no usable answer, no questions", project)
        return ClarifyResponse()

    # --- draft --------------------------------------------------------------------------------------------------

    async def admit_draft(self, principal: Principal, request: DraftRequest) -> DraftInput:
        """Everything that may refuse the request, done before the event stream opens (so refusals are HTTP
        problems)."""

        answers: list[prompts.QA] = []
        for index, item in enumerate(request.answers or ()):
            if not "".join(item.answer.split()):
                continue  # skipped question
            answers.append(
                prompts.QA(
                    question=clean_prompt(item.question, self._max_prompt_chars, f"answers.{index}.question"),
                    answer=clean_prompt(item.answer, self._max_prompt_chars, f"answers.{index}.answer"),
                )
            )
        prompt = await self._admit(principal, request.project_id, request.prompt)
        return DraftInput(principal.user_id, request.project_id, request.language, prompt, tuple(answers))

    async def stream_draft(self, draft: DraftInput) -> AsyncIterator[DraftEvent]:
        """`delta` {text} events while the writer answers, then exactly one `done` or `error`. `reset` {reason}
        means: forget the text shown so far, the writer is asked again. Closing the iterator early cancels the
        model call."""

        queue: asyncio.Queue[DraftEvent | None] = asyncio.Queue()
        task = asyncio.create_task(self._run_draft(draft, queue.put_nowait), name="requirements-draft")
        try:
            while (event := await queue.get()) is not None:
                yield event
        finally:
            if not task.done():
                log.info("Draft for project %s: client went away, cancelling the model call", draft.project_id)
                task.cancel()

    async def _run_draft(self, draft: DraftInput, emit: Callable[[DraftEvent | None], None]) -> None:
        try:
            emit(await self._draft(draft, emit))
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Draft for project %s failed", draft.project_id)
            emit(("error", {"code": ErrorCode.INTERNAL.value, "message": "the requirements could not be written"}))
        finally:
            emit(None)

    async def _draft(self, draft: DraftInput, emit: Callable[[DraftEvent | None], None]) -> DraftEvent:
        """Streams deltas through `emit` and returns the closing event."""

        user, project = draft.user_id, draft.project_id
        if self._ft_prompt is not None:
            pairs = [(qa.question, qa.answer) for qa in draft.answers]
            messages = self._ft_prompt.render(draft.prompt, draft.language, pairs)
        else:
            messages = prompts.draft_messages(draft.prompt, draft.language, draft.answers, self._prompt_version)
        attempts = self._draft_attempts
        for attempt in range(attempts):
            if attempt and not await self._quota_left(user):
                return _error(ErrorCode.QUOTA_EXCEEDED, "the daily AI token quota is used up")
            stream = DraftStream()

            def forward(chunk: str, stream: DraftStream = stream) -> None:
                if new := stream.feed(chunk):
                    emit(("delta", {"text": new}))

            try:
                completion = await self._draft_llm.complete(messages, bypass_cache=attempt > 0, on_delta=forward)
            except ModelCallFailed as failure:
                await self._record_failure(user, project, DRAFT_STEP, attempt, self._draft_llm, failure)
                code = ErrorCode.MODEL_TIMEOUT if failure.timeout else ErrorCode.MODEL_ERROR
                return _error(code, failure.reason)
            text = clean_draft(completion.content)
            refusal = draft_problem(completion.content, text)
            if refusal is None:
                await self._record(user, project, DRAFT_STEP, attempt, completion, StepOutcome.ACCEPTED)
                check: DraftCheck | None = None
                checked: Completion | None = None
                if self._self_check:
                    text, check, checked = await self._check(draft, text)
                    if check.outcome == "changed":
                        emit(("reset", {"reason": CHECK_STEP}))
                        for line in text.splitlines(keepends=True):
                            emit(("delta", {"text": line}))
                done = self._done(draft, text, completion, attempt, check, checked)
                return ("done", done.model_dump(by_alias=True))
            await self._record(user, project, DRAFT_STEP, attempt, completion, StepOutcome.REJECTED, refusal.code)
            log.info("Draft for project %s: answer refused (%s), attempt %d", project, refusal, attempt)
            if attempt + 1 < attempts:
                if stream.shown:
                    emit(("reset", {"reason": refusal.code}))
                messages = prompts.draft_retry(messages, completion.content, str(refusal))
        times = "twice" if attempts == ATTEMPTS else "in its one attempt"
        return _error(ErrorCode.INVALID_OUTPUT, f"the writer did not answer with a requirements text, {times}")

    async def _check(self, draft: DraftInput, text: str) -> tuple[str, DraftCheck, Completion | None]:
        """writer-1.1's self-check of an accepted draft: (final text, what happened, the check's completion)."""

        user, project = draft.user_id, draft.project_id
        if not await self._quota_left(user):
            log.info("Draft check for project %s: skipped, the daily quota is used up", project)
            return text, DraftCheck(outcome="kept-first", reason=ErrorCode.QUOTA_EXCEEDED.value), None
        messages = prompts.check_messages(text, draft.prompt, draft.language)
        try:
            completion = await self._draft_llm.complete(messages)
        except ModelCallFailed as failure:
            await self._record_failure(user, project, CHECK_STEP, 0, self._draft_llm, failure)
            log.warning("Draft check for project %s: model call failed (%s), first draft kept", project, failure.reason)
            code = ErrorCode.MODEL_TIMEOUT if failure.timeout else ErrorCode.MODEL_ERROR
            return text, DraftCheck(outcome="kept-first", reason=code.value), None
        result = judge_check(completion.content, text)
        if result.refusal is None:
            await self._record(user, project, CHECK_STEP, 0, completion, StepOutcome.ACCEPTED)
        else:
            await self._record(user, project, CHECK_STEP, 0, completion, StepOutcome.REJECTED, result.refusal.code)
        log.info(
            "Draft check for project %s: %s%s, %d -> %d words, latency=%d ms",
            project,
            result.outcome,
            f" ({result.refusal})" if result.refusal else "",
            word_count(text),
            word_count(result.text),
            completion.latency_ms,
        )
        reason = result.refusal.code if result.refusal else None
        return result.text, DraftCheck(outcome=result.outcome, reason=reason), completion

    def _done(
        self,
        draft: DraftInput,
        text: str,
        completion: Completion,
        attempt: int,
        check: DraftCheck | None,
        checked: Completion | None,
    ) -> DraftDone:
        words = word_count(text)
        warnings: list[DraftWarning] = []
        if not MIN_WORDS <= words <= MAX_WORDS:
            warnings.append(DraftWarning(code="length", message=f"the text has {words} words; 150 to 350 are expected"))
            log.warning("Draft for project %s: %d words, outside %d-%d", draft.project_id, words, MIN_WORDS, MAX_WORDS)
        log.info(
            "Draft for project %s: %d words, lang=%s answers=%d attempt=%d latency=%d ms prompt=%s check=%s",
            draft.project_id,
            words,
            draft.language,
            len(draft.answers),
            attempt,
            completion.latency_ms,
            self._prompt_version,
            check.outcome if check else "off",
        )
        # Tokens of the calls behind the final text: the accepted draft and, when it answered, the check.
        calls = [completion] if checked is None else [completion, checked]
        return DraftDone(
            text=text,
            words=words,
            model=completion.model,
            tokens_in=sum(c.tokens_in for c in calls),
            tokens_out=sum(c.tokens_out for c in calls),
            warnings=warnings,
            prompt_version=self._prompt_version,
            check=check,
        )

    # --- usage --------------------------------------------------------------------------------------------------

    async def _record(
        self,
        user: UUID,
        project: UUID,
        step: str,
        attempt: int,
        completion: Completion,
        outcome: StepOutcome,
        error_code: str | None = None,
    ) -> None:
        await self._meter.record_call(
            user,
            project,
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
                cache_hit=completion.cache_hit,
                cost_usd=completion.cost_usd,
                fallback=completion.fallback,
            ),
        )

    async def _record_failure(
        self, user: UUID, project: UUID, step: str, attempt: int, llm: LiteLLMClient, failure: ModelCallFailed
    ) -> None:
        await self._meter.record_call(
            user,
            project,
            StepRecord(
                step=step,
                attempt=attempt,
                model=llm.alias,
                requested_model=llm.alias,
                outcome=(StepOutcome.TIMEOUT if failure.timeout else StepOutcome.ERROR).value,
                error_code="timeout" if failure.timeout else "model-error",
                latency_ms=failure.latency_ms,
            ),
        )


def _error(code: ErrorCode, message: str) -> DraftEvent:
    return ("error", {"code": code.value, "message": message})
