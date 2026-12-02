"""Requirements writer vocabulary (W14): a short request in, clarifying questions or a drafted requirements text out.

The drafted text goes back to the user for review; only what they approve becomes the prompt of a generate job.
"""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

Language = Literal["vi", "en"]

MAX_QUESTIONS = 3
MAX_SUGGESTIONS = 4
# Room for the questions the clarify step asks plus a few the user adds; each answer is short free text.
MAX_ANSWERS = 6
MAX_QUESTION_CHARS = 300
MAX_ANSWER_CHARS = 1_000


class _CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")


class ClarifyRequest(_CamelModel):
    project_id: UUID
    prompt: str = Field(min_length=1)
    language: Language


class Question(_CamelModel):
    id: str
    text: str
    suggestions: list[str] = Field(default_factory=list, max_length=MAX_SUGGESTIONS)


class ClarifyResponse(_CamelModel):
    """0 to 3 questions; none when the request is specific enough or the writer could not answer usably."""

    questions: list[Question] = Field(default_factory=list, max_length=MAX_QUESTIONS)


class Answer(_CamelModel):
    question_id: str = Field(min_length=1, max_length=32)
    # The question as shown, so the draft prompt does not depend on the server remembering the clarify call.
    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)
    # A blank answer (question skipped) is accepted and left out of the prompt.
    answer: str = Field(max_length=MAX_ANSWER_CHARS)


class DraftRequest(_CamelModel):
    project_id: UUID
    prompt: str = Field(min_length=1)
    language: Language
    answers: list[Answer] | None = Field(default=None, max_length=MAX_ANSWERS)


class DraftWarning(_CamelModel):
    code: str
    message: str


class DraftCheck(_CamelModel):
    """What writer-1.1's self-check did: `changed` (the text was corrected, after a `reset`), `unchanged`, or
    `kept-first` — the check failed, answered unusably or was skipped for the quota (`reason`), and the first draft
    stands."""

    outcome: Literal["changed", "unchanged", "kept-first"]
    reason: str | None = None


class DraftDone(_CamelModel):
    """The final text — fences and think blocks removed — which replaces whatever the `delta` events showed.
    `tokensIn`/`tokensOut` are those of the draft call; `check` is null when no self-check ran (writer-1.0, or
    AI_WRITER_CHECK off)."""

    text: str
    words: int
    model: str
    tokens_in: int
    tokens_out: int
    warnings: list[DraftWarning] = Field(default_factory=list)
    prompt_version: str
    check: DraftCheck | None = None
