"""What happens to a prompt before it is stored: control characters removed, length checked, personal data masked."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass

# Masks are deterministic and conservative: they catch the obvious identifiers a requirements text may carry, and
# never touch domain words. The model still receives the text as written; only the stored copy is masked.
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# A URL ends before trailing sentence punctuation.
_URL = re.compile(r"\bhttps?://[^\s<>\"']*[^\s<>\"'.,;:!?)]", re.IGNORECASE)
# Nine or more digits, optionally led by + and split by spaces, dots or dashes: phone numbers, not years or prices.
_PHONE = re.compile(r"(?<![\w])\+?\d(?:[ .-]?\d){8,}(?![\w])")


class PromptRejected(ValueError):
    """The prompt cannot be accepted as it is; the message is safe to show to the user."""


def clean(prompt: str, max_chars: int) -> str:
    """Drop control characters other than line breaks and tabs, trim, and refuse a prompt outside 1..max_chars.

    An over-long prompt is refused, never cut: a silently shortened requirements text yields a diagram that misses
    whatever was at the end.
    """

    text = prompt.replace("\r\n", "\n")
    text = "".join(ch for ch in text if ch in "\n\t" or unicodedata.category(ch) != "Cc").strip()
    if not text:
        raise PromptRejected("prompt must not be blank")
    if len(text) > max_chars:
        raise PromptRejected(f"prompt is longer than {max_chars} characters")
    return text


@dataclass(frozen=True)
class StoredPrompt:
    text: str
    anonymized: bool
    sha256: str
    input_chars: int


def for_storage(prompt: str, *, store_raw: bool) -> StoredPrompt:
    digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    if store_raw:
        return StoredPrompt(prompt, anonymized=False, sha256=digest, input_chars=len(prompt))
    masked = _EMAIL.sub("<email>", prompt)
    masked = _URL.sub("<url>", masked)
    masked = _PHONE.sub("<phone>", masked)
    return StoredPrompt(masked, anonymized=True, sha256=digest, input_chars=len(prompt))
