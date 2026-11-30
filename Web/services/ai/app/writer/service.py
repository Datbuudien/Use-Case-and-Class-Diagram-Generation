"""Use cases behind /ai/requirements: who may ask, what the writer is asked, what is charged and recorded.

Both calls pass the same checks as starting a job (cleaned prompt, editor role, quota) and every model call is
charged to the daily quota and announced as `usage.recorded` (step `clarify` / `draft`, no job). Clarify never
blocks the user: whatever goes wrong after the checks, the answer is "no questions". A draft streams; a client that
goes away cancels the model call with it.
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
    DraftDone,
    DraftRequest,
    DraftWarning,
    Language,
)
from app.usage.meter import Meter
from app.usage.quota import Quota
from app.writer import prompts
from app.writer.output import (
    MAX_WORDS,
    MIN_WORDS,
    DraftStream,
    InvalidAnswer,
    clean_draft,
    draft_problem,
    parse_questions,
    word_count,
)

log = logging.getLogger(__name__)

CLARIFY_STEP = "clarify"
DRAFT_STEP = "draft"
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
    ) -> None:
        self._projects = projects
        self._quota = quota
        self._meter = meter
        self._clarify_llm = clarify_llm
        self._draft_llm = draft_llm
        self._max_prompt_chars = max_prompt_chars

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
        messages = prompts.draft_messages(draft.prompt, draft.language, draft.answers)
        for attempt in range(ATTEMPTS):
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
                return ("done", self._done(draft, text, completion, attempt).model_dump(by_alias=True))
            await self._record(user, project, DRAFT_STEP, attempt, completion, StepOutcome.REJECTED, refusal.code)
            log.info("Draft for project %s: answer refused (%s), attempt %d", project, refusal, attempt)
            if attempt + 1 < ATTEMPTS:
                if stream.shown:
                    emit(("reset", {"reason": refusal.code}))
                messages = prompts.draft_retry(messages, completion.content, str(refusal))
        return _error(ErrorCode.INVALID_OUTPUT, "the writer did not answer with a requirements text, twice")

    def _done(self, draft: DraftInput, text: str, completion: Completion, attempt: int) -> DraftDone:
        words = word_count(text)
        warnings: list[DraftWarning] = []
        if not MIN_WORDS <= words <= MAX_WORDS:
            warnings.append(DraftWarning(code="length", message=f"the text has {words} words; 150 to 350 are expected"))
            log.warning("Draft for project %s: %d words, outside %d-%d", draft.project_id, words, MIN_WORDS, MAX_WORDS)
        log.info(
            "Draft for project %s: %d words, lang=%s answers=%d attempt=%d latency=%d ms",
            draft.project_id,
            words,
            draft.language,
            len(draft.answers),
            attempt,
            completion.latency_ms,
        )
        return DraftDone(
            text=text,
            words=words,
            model=completion.model,
            tokens_in=completion.tokens_in,
            tokens_out=completion.tokens_out,
            warnings=warnings,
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
