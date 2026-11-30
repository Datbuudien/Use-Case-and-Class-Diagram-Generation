"""What the writer's answers are turned into: questions parsed from JSON, a draft cleaned of think blocks and code
fences, and the check that refuses a draft that is JSON instead of plain text.

A draft streams to the user while it is written. DraftStream decides from the first characters whether the answer
is a JSON object (then nothing of it is shown) and leaves out a leading think block and a wrapping code fence. Only
the final text — `clean_draft` of the whole answer — is authoritative.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.domain.requirements import MAX_QUESTIONS, MAX_SUGGESTIONS, Question

_THINK_OPEN = "<think>"
_THINK_CLOSE = "</think>"
_THINK_BLOCK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_FENCE = "```"
_FENCED = re.compile(r"^```[^\n]*\n(?P<body>.*?)(?:\n?```.*)?$", re.DOTALL)
_JSON_FENCE = re.compile(r"```\s*json\b", re.IGNORECASE)

MAX_QUESTION_TEXT = 300
MAX_SUGGESTION_TEXT = 80
MIN_WORDS = 120
MAX_WORDS = 400


class InvalidAnswer(ValueError):
    """The answer cannot be used; the message names why, in a few words, for the retry prompt. `code` is the
    usage event's errorCode, in the dataset gate's `output.*` vocabulary."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code


# --- clarify --------------------------------------------------------------------------------------------------------


class _ModelQuestion(BaseModel):
    # The writer may add keys of its own (a reason, a category): they are ignored, not a reason to refuse.
    model_config = ConfigDict(extra="ignore")

    text: str = Field(min_length=1)
    suggestions: list[str] = Field(default_factory=list)

    @field_validator("text")
    @classmethod
    def _text(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("blank question")
        return value[:MAX_QUESTION_TEXT]


class _ModelAnswer(BaseModel):
    model_config = ConfigDict(extra="ignore")

    questions: list[_ModelQuestion]


def strip_wrappers(text: str) -> str:
    """The answer without think blocks and without a code fence around all of it."""

    text = _THINK_BLOCK.sub("", text.replace("\r\n", "\n")).strip()
    if text.lower().startswith(_THINK_OPEN):
        # A think block that never closed: whatever follows the tag is still thinking.
        return ""
    fenced = _FENCED.match(text)
    if fenced:
        text = fenced.group("body").strip()
    return text


def parse_questions(answer: str) -> list[Question]:
    """0 to 3 questions with up to 4 suggestions each, ids renumbered q1…q3. Raises InvalidAnswer."""

    text = strip_wrappers(answer)
    data: object
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise InvalidAnswer("output.invalid_json", "no JSON object") from None
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError as error:
            raise InvalidAnswer("output.invalid_json", "broken JSON") from error
    try:
        parsed = _ModelAnswer.model_validate(data)
    except ValidationError as error:
        raise InvalidAnswer("output.schema", "not the questions shape") from error
    questions: list[Question] = []
    for item in parsed.questions[:MAX_QUESTIONS]:
        suggestions: list[str] = []
        for raw in item.suggestions:
            suggestion = " ".join(str(raw).split())[:MAX_SUGGESTION_TEXT]
            if suggestion and suggestion not in suggestions:
                suggestions.append(suggestion)
        questions.append(
            Question(id=f"q{len(questions) + 1}", text=item.text, suggestions=suggestions[:MAX_SUGGESTIONS])
        )
    return questions


# --- draft ----------------------------------------------------------------------------------------------------------


def clean_draft(answer: str) -> str:
    return strip_wrappers(answer)


def looks_like_json(raw: str, cleaned: str) -> bool:
    """JSON where plain text was asked for: the text starts like a JSON value, parses as one, or the answer holds a
    ```json fence anywhere."""

    if _JSON_FENCE.search(raw):
        return True
    if cleaned[:1] in ("{", "["):
        return True
    try:
        return isinstance(json.loads(cleaned), dict | list)
    except (json.JSONDecodeError, ValueError):
        return False


def word_count(text: str) -> int:
    # Whitespace-separated: a Vietnamese syllable counts as one word, as in the training statistics.
    return len(text.split())


def draft_problem(raw: str, cleaned: str) -> InvalidAnswer | None:
    """Why the draft cannot be used, or None."""

    if not cleaned:
        return InvalidAnswer("output.empty", "empty")
    if looks_like_json(raw, cleaned):
        return InvalidAnswer("output.json", "JSON, not plain text")
    return None


@dataclass
class DraftStream:
    """Feeds on the answer as it streams and returns, piece by piece, the text the user may see.

    Undecided while the start may still be a think tag, a fence line or a JSON value; once decided, each `feed`
    returns what is new. A wrapping fence is cut at its closing backticks. Whatever was shown is a prefix of
    `clean_draft(raw)` except in the rare answer that turns out to be JSON after some prose — then the caller tells
    the client to discard it.
    """

    raw: str = ""
    shown: str = ""
    json_start: bool = False

    def feed(self, chunk: str) -> str:
        self.raw += chunk
        visible = self._visible()
        if visible is None or not visible.startswith(self.shown):
            return ""
        new = visible[len(self.shown) :]
        self.shown = visible
        return new

    def _visible(self) -> str | None:
        text = self.raw.replace("\r\n", "\n").lstrip()
        fenced = False
        while True:
            lowered = text.lower()
            if lowered.startswith(_THINK_OPEN):
                close = lowered.find(_THINK_CLOSE)
                if close < 0:
                    return None
                text = text[close + len(_THINK_CLOSE) :].lstrip()
                continue
            if _THINK_OPEN.startswith(lowered) and text:
                return None  # maybe the start of a think tag
            if not fenced and text.startswith(_FENCE):
                newline = text.find("\n")
                if newline < 0:
                    return None
                if text[len(_FENCE) : newline].strip().lower() == "json":
                    self.json_start = True
                    return None
                text, fenced = text[newline + 1 :].lstrip(), True
                continue
            if not fenced and _FENCE.startswith(text) and text:
                return None  # maybe the start of a fence
            break
        if not text:
            return None
        if text[0] in "{[":
            self.json_start = True
            return None
        if fenced:
            close = text.find(_FENCE)
            text = text[:close] if close >= 0 else text.rstrip("`")
        return text
