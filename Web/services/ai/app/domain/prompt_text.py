"""What happens to a prompt before it is stored: control characters removed, length checked, personal data masked."""

from __future__ import annotations

import hashlib
import unicodedata
from dataclasses import dataclass

from app.domain import pii

# The stored copy has contacts masked (deterministic, never touching domain words); names are left as written because
# a stored prompt becomes the requirements of a later edit. The model always receives the text as written.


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
    return StoredPrompt(pii.mask_contacts(prompt), anonymized=True, sha256=digest, input_chars=len(prompt))
