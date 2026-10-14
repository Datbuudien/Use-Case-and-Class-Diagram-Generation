"""Name matching between predicted and gold elements.

Default: exact match after normalization, then a greedy fuzzy match (ratio >= 0.85), as PLAN 9.1 specifies. A
semantic matcher (for example an LLM judge, as in the SoSyM 2026 protocol) can be plugged in; its matches are capped
so a judge can never claim more true positives than there are predictions.
"""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Callable, Iterable

FUZZY_THRESHOLD = 0.85
SemanticMatcher = Callable[[list[str], list[str]], dict[str, str]]  # (pred, gold) -> {gold: pred}


def normalize(name: str) -> str:
    """lowercase, no accents, camelCase/snake_case split, crude singular (PLAN 9.1 normalisation)."""

    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", text).replace("_", " ").replace("-", " ").lower()
    words = []
    for word in text.split():
        if len(word) > 3 and word.endswith("ies"):
            word = word[:-3] + "y"
        elif len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        words.append(word)
    return " ".join(words)


def match_names(
    predicted: Iterable[str],
    gold: Iterable[str],
    *,
    threshold: float = FUZZY_THRESHOLD,
    semantic: SemanticMatcher | None = None,
) -> dict[str, str]:
    """One-to-one mapping gold name -> predicted name."""

    pred = list(dict.fromkeys(predicted))
    gold_names = list(dict.fromkeys(gold))
    mapping: dict[str, str] = {}
    used: set[str] = set()
    by_norm: dict[str, str] = {}
    for name in pred:
        by_norm.setdefault(normalize(name), name)
    for name in gold_names:
        hit = by_norm.get(normalize(name))
        if hit is not None and hit not in used:
            mapping[name] = hit
            used.add(hit)
    candidates = sorted(
        (
            (SequenceMatcher(None, normalize(g), normalize(p)).ratio(), g, p)
            for g in gold_names
            if g not in mapping
            for p in pred
            if p not in used
        ),
        reverse=True,
    )
    for ratio, g, p in candidates:
        if ratio < threshold:
            break
        if g in mapping or p in used:
            continue
        mapping[g] = p
        used.add(p)
    if semantic is not None:
        rest_gold = [g for g in gold_names if g not in mapping]
        rest_pred = [p for p in pred if p not in used]
        if rest_gold and rest_pred:
            for g, p in semantic(rest_pred, rest_gold).items():
                if g in rest_gold and p in rest_pred and g not in mapping and p not in used:
                    mapping[g] = p
                    used.add(p)
    return mapping


__all__ = ["FUZZY_THRESHOLD", "SemanticMatcher", "match_names", "normalize"]
