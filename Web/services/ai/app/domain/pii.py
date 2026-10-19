"""Masking of personal data in free text: e-mail addresses, URLs, phone numbers and personal names.

Contacts are masked wherever a prompt is stored (prompt_text.for_storage). Names are masked only when jobs leave the
service for analysis (app.analysis.job_export): a stored prompt is fed back to the model as the requirements of a
later edit, and a heuristic name mask must never change what the model is told.

Every mask is deterministic. Names are recognised by evidence, never by a dictionary of every name:
- a Vietnamese surname followed by capitalised given names (`Nguyễn Văn An`, `Tran Thi Mai`);
- an honorific followed by capitalised words (`ông Minh`, `Dr. Smith`);
- a phrase that introduces a name (`tên là Lan`, `my name is John Smith`);
- a common English given name followed by a capitalised surname (`Alice Johnson`).
Title-case phrases (`Quản Lý Đặt Phòng`, `Tiếng Anh Giao Tiếp`) and common compounds that start with a surname-like
word (`Hồ Sơ`, `Lý Do`, `Đào Tạo`) are left alone; a single capitalised word is never taken for a name on its own.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# A URL ends before trailing sentence punctuation.
URL = re.compile(r"\bhttps?://[^\s<>\"']*[^\s<>\"'.,;:!?)]", re.IGNORECASE)
# Nine or more digits, optionally led by + and split by spaces, dots, dashes or an area code in brackets: phone
# numbers, not years or prices.
PHONE = re.compile(r"(?<![\w(])\+?\(?\d(?:\)?[ .-]?\(?\d){8,}(?![\w])")

NAME_MASK = "<name>"

# Surnames that are hardly ever anything else: one capitalised given name after them is enough.
_SURNAMES = frozenset(
    "Nguyễn Trần Lê Phạm Hoàng Huỳnh Phan Vũ Võ Đặng Bùi Đỗ Ngô Dương Đinh Trịnh Đoàn Trương Vương Quách Kiều"
    " Nguyen Tran Pham Hoang Huynh Phan Vu Vo Dang Bui Ngo Duong Dinh Trinh Doan Truong".split()
)
# Surnames that are also ordinary words (hồ, lý, lương, cao, mai, hà, đào, lâm, tô, tạ, châu, thái, mạc, lưu, hồng):
# only a full name of three or more words counts.
_AMBIGUOUS_SURNAMES = frozenset(
    "Hồ Lý Lương Cao Mai Hà Đào Lâm Tô Tạ Châu Thái Mạc Lưu Hồng Lại Từ Đàm Le Ho Ly Luong Dao Chau Luu".split()
)
# Second words that turn a surname-like word into a common noun (`Hồ Sơ`, `Lý Do`, `Vũ Trụ`, `Đào Tạo`...).
_COMPOUND_SECOND = frozenset(
    "sơ do thuyết luận lịch cơ cấp nội tạo sàng màu trụ gia sản giá điểm học tầng trình tĩnh thực khoản"
    " thuế lực ngày tháng đơn hàng ăn tâm".split()
)
# Followed by a capitalised word, these introduce a person. Titles are evidence anywhere; Vietnamese forms of address
# (often written in lower case) are also ordinary words (`Tiếng Anh`, `Cô Đơn`), so not inside a title-case phrase.
_TITLES = frozenset("Mr Mrs Ms Miss Dr Prof Sir Madam".split())
_HONORIFICS = _TITLES | frozenset("Ông Bà Anh Chị Cô Chú Thầy Bác ông bà anh chị cô chú thầy bác".split())
# Phrases after which the next capitalised words are a name.
_NAME_CUE = re.compile(
    r"(?:\b(?:tên(?: tôi| của tôi| em)? là|họ (?:và )?tên(?: là)?|my name is|full name is|full name:|I am|I'm)"
    r"[ \t:]+)$",
    re.IGNORECASE,
)
_CUE_WINDOW = 40
# Places named after a person, written exactly like a full name.
_PLACES = frozenset({"Hồ Chí Minh", "Ho Chi Minh"})
# Common English given names. Words that are also domain nouns or verbs (Bill, Mark, Grant, Will, Jack, Rose...) are
# left out: `Bill Payment` is a use case, not a person.
_GIVEN_NAMES = frozenset(
    "Alice Bob Carol Charlie David Daniel Emily Emma Frank George Hannah Henry Jane James Jennifer John Joseph Kate"
    " Laura Linda Lisa Mary Michael Nancy Olivia Paul Peter Robert Sarah Sophia Susan Thomas William".split()
)

_TOKEN = re.compile(r"[^\W\d_]+")
# Words of one name are separated by spaces only; an honorific may carry a full stop (`Dr. Smith`).
_NAME_GAP = re.compile(r"[ \t]+")
_HONORIFIC_GAP = re.compile(r"\.?[ \t]+")


@dataclass(frozen=True)
class Scrubbed:
    text: str
    # How many of each kind were masked: email, url, phone, name.
    masked: Counter[str] = field(default_factory=Counter)


def mask_contacts(text: str, counts: Counter[str] | None = None) -> str:
    """E-mail addresses, URLs and phone numbers → `<email>`, `<url>`, `<phone>`."""

    for kind, pattern in (("email", EMAIL), ("url", URL), ("phone", PHONE)):
        text, n = pattern.subn(f"<{kind}>", text)
        if counts is not None and n:
            counts[kind] += n
    return text


def scrub(text: str) -> Scrubbed:
    """Contacts and personal names masked. Idempotent: masks are never masked again."""

    counts: Counter[str] = Counter()
    masked = mask_contacts(text, counts)
    masked, names = _mask_names(masked)
    if names:
        counts["name"] += names
    return Scrubbed(masked, counts)


@dataclass(frozen=True)
class _Token:
    start: int
    end: int
    text: str

    @property
    def capitalised(self) -> bool:
        return self.text[0].isupper()


def _mask_names(text: str) -> tuple[str, int]:
    tokens = [_Token(m.start(), m.end(), m.group()) for m in _TOKEN.finditer(text)]
    spans: list[tuple[int, int]] = []
    i = 0
    while i < len(tokens):
        span = _name_at(text, tokens, i)
        if span is None:
            i += 1
            continue
        first, last = span
        spans.append((tokens[first].start, tokens[last].end))
        i = last + 1
    for start, end in reversed(spans):
        text = text[:start] + NAME_MASK + text[end:]
    return text, len(spans)


def _name_at(text: str, tokens: list[_Token], i: int) -> tuple[int, int] | None:
    """(first, last) token index of a name that starts at or right after token i, or None."""

    token = tokens[i]
    # The longest cue is a few words long; looking further back would only cost time on long prompts.
    if token.capitalised and _NAME_CUE.search(text[max(0, token.start - _CUE_WINDOW) : token.start]):
        return i, _capitalised_run(text, tokens, i, limit=4)
    title = _in_title_case(text, tokens, i)
    if token.text in _HONORIFICS:
        if (title and token.text not in _TITLES) or i + 1 >= len(tokens):
            return None
        nxt = tokens[i + 1]
        if nxt.capitalised and _HONORIFIC_GAP.fullmatch(text[token.end : nxt.start]):
            return i + 1, _capitalised_run(text, tokens, i + 1, limit=3)
        return None
    if not token.capitalised:
        return None
    last = _capitalised_run(text, tokens, i, limit=4)
    given = last - i
    if given and tokens[i + 1].text.lower() in _COMPOUND_SECOND:
        return None
    if text[token.start : tokens[last].end] in _PLACES:
        return None
    # Inside a title-case phrase only a full name (surname + two given names) is evidence enough.
    if token.text in _SURNAMES and given >= (2 if title else 1):
        return i, last
    if title:
        return None
    if token.text in _AMBIGUOUS_SURNAMES and given >= 2:
        return i, last
    if token.text in _GIVEN_NAMES and given >= 1:
        return i, i + 1
    return None


def _capitalised_run(text: str, tokens: list[_Token], i: int, *, limit: int) -> int:
    """Index of the last token of the run of capitalised words that starts at i (at most `limit` words)."""

    last = i
    while (
        last + 1 < len(tokens)
        and last + 1 - i < limit
        and tokens[last + 1].capitalised
        and _NAME_GAP.fullmatch(text[tokens[last].end : tokens[last + 1].start])
    ):
        last += 1
    return last


def _in_title_case(text: str, tokens: list[_Token], i: int) -> bool:
    """Token i continues a capitalised phrase (`Quản Lý ...`), unless what precedes it is an honorific."""

    if i == 0:
        return False
    prev = tokens[i - 1]
    return (
        prev.capitalised
        and prev.text not in _HONORIFICS
        and _NAME_GAP.fullmatch(text[prev.end : tokens[i].start]) is not None
    )
