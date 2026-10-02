"""Deterministic two-key adjudication for pipeline v1 (architecture decision 2026-09-30).

A defect blocks a source only when two keys hold it: both judges raise it, or one raises it and the other confirms
it in a single bounded confirmation turn. After the first review the list of issues to fix is frozen; later rounds
only check that frozen issues were resolved and look for regressions inside the change closure of the fix.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Iterable, Literal

from .review_contract import Verdict, VerdictIssue

Judge = Literal["codex", "claude"]
JUDGES: tuple[Judge, Judge] = ("codex", "claude")
ELEMENT_PREFIXES = ("usecase:", "class:")
MAX_FIX_ROUNDS = 2


def other(judge: str) -> Judge:
    return "claude" if judge == "codex" else "codex"


def element_targets(issue: VerdictIssue) -> frozenset[str]:
    """Targets that name a diagram element; requirements/seed targets are not matchable."""

    return frozenset(target for target in issue.targets if target.startswith(ELEMENT_PREFIXES))


def strong_match(left: VerdictIssue, right: VerdictIssue) -> bool:
    """Same rubric code and diagram, and at least one shared element target."""

    return (
        left.rubric == right.rubric
        and left.diagram == right.diagram
        and bool(element_targets(left) & element_targets(right))
    )


def same_defect(left: VerdictIssue, right: VerdictIssue) -> bool:
    """Match an issue against a frozen one: strong match, or both target no element with the same clause."""

    if strong_match(left, right):
        return True
    return (
        not element_targets(left)
        and not element_targets(right)
        and left.clause == right.clause
        and left.diagram == right.diagram
    )


def majors(verdict: Verdict) -> list[VerdictIssue]:
    return [issue for issue in verdict.issues if issue.severity == "major"]


@dataclass(frozen=True)
class CriticalOutcome:
    decision: Literal["reject", "quarantine"]
    reason: str


def critical_outcome(verdicts: dict[str, Verdict]) -> CriticalOutcome | None:
    """Two criticals with the same reason reject; any other critical quarantines for audit."""

    holders = {judge: verdict for judge, verdict in verdicts.items() if verdict.decision == "reject"}
    if not holders:
        return None
    if len(holders) == 2:
        reasons = {verdict.rejectReason for verdict in holders.values()}
        if len(reasons) == 1:
            return CriticalOutcome("reject", f"both judges critical: {next(iter(reasons))}")
        return CriticalOutcome("quarantine", "both judges critical with different reasons")
    return CriticalOutcome("quarantine", f"single critical from {next(iter(holders))}")


@dataclass(frozen=True)
class RoundMatch:
    matched: list[tuple[VerdictIssue, VerdictIssue]]
    unmatched: dict[str, list[VerdictIssue]]


def match_round(verdicts: dict[str, Verdict]) -> RoundMatch:
    """Pair majors across judges; everything unpaired needs the other judge's confirmation."""

    left_judge, right_judge = JUDGES
    left = majors(verdicts[left_judge]) if left_judge in verdicts else []
    right = majors(verdicts[right_judge]) if right_judge in verdicts else []
    used: set[int] = set()
    matched: list[tuple[VerdictIssue, VerdictIssue]] = []
    left_unmatched: list[VerdictIssue] = []
    for issue in left:
        partner = next(
            (index for index, candidate in enumerate(right) if index not in used and strong_match(issue, candidate)),
            None,
        )
        if partner is None:
            left_unmatched.append(issue)
        else:
            used.add(partner)
            matched.append((issue, right[partner]))
    right_unmatched = [issue for index, issue in enumerate(right) if index not in used]
    return RoundMatch(matched, {left_judge: left_unmatched, right_judge: right_unmatched})


RELATION_CLAUSES = frozenset({"R3.2", "R4.1", "R4.2"})


def is_relation_issue(issue: dict[str, Any]) -> bool:
    """include/extend/generalization, relation kind or multiplicity, or an invented relation (R2.1 on e*/r* ids)."""

    if issue.get("clause") in RELATION_CLAUSES:
        return True
    if issue.get("clause") != "R2.1":
        return False
    ids = [str(target).split(":", 1)[-1] for target in issue.get("targets") or []]
    return any(value[:1] in {"e", "r"} and value[1:].isdigit() for value in ids)


def effective_stance(issue: dict[str, Any], stance: str, evidence_kinds: Iterable[str]) -> str:
    """Owner rule (2026-10-01): a relation defect is refuted only with a verbatim requirement quote."""

    if stance == "refute" and is_relation_issue(issue) and "requirement_quote" not in set(evidence_kinds):
        return "confirm"
    return stance


def issue_key(issue: VerdictIssue) -> str:
    return json.dumps(issue.model_dump(), sort_keys=True, ensure_ascii=False)


Classification = Literal["frozen", "regression", "late"]


def classify(issue: VerdictIssue, frozen: Iterable[VerdictIssue], closure: frozenset[str]) -> Classification:
    """frozen = a still-unresolved frozen issue; regression = inside the fix's change closure; late = neither."""

    if any(same_defect(issue, item) for item in frozen):
        return "frozen"
    if element_targets(issue) & closure:
        return "regression"
    return "late"


@dataclass
class RoundDecision:
    decision: Literal["accept", "fix", "reject", "quarantine"]
    reason: str
    blocking: list[VerdictIssue] = field(default_factory=list)
    new_frozen: list[VerdictIssue] = field(default_factory=list)
    audit_flags: list[dict[str, Any]] = field(default_factory=list)


def disputed_for_confirmation(
    match: RoundMatch,
    *,
    fix_round: int,
    frozen: list[VerdictIssue],
    closure: frozenset[str],
) -> dict[str, list[VerdictIssue]]:
    """Issues each confirming judge must answer (keyed by the confirming judge).

    First review: every unmatched major. Fix rounds: only unmatched majors that could still block (frozen or
    regression); late one-sided majors never block, so they are not worth a confirmation call.
    """

    result: dict[str, list[VerdictIssue]] = {}
    for raiser, issues in match.unmatched.items():
        selected = [
            issue
            for issue in issues
            if fix_round == 0 or classify(issue, frozen, closure) in {"frozen", "regression"}
        ]
        if selected:
            result[other(raiser)] = selected
    return result


def decide_round(
    verdicts: dict[str, Verdict],
    *,
    fix_round: int,
    frozen: list[VerdictIssue],
    closure: frozenset[str],
    confirmations: dict[str, dict[str, str]],
) -> RoundDecision:
    """Terminal or fix decision once every required confirmation is available.

    ``confirmations[confirming_judge][issue_key] = "confirm" | "refute"``.
    """

    critical = critical_outcome(verdicts)
    if critical is not None:
        return RoundDecision(critical.decision, critical.reason)
    match = match_round(verdicts)
    confirmed: list[VerdictIssue] = []
    flags: list[dict[str, Any]] = []
    late_confirmed: list[VerdictIssue] = []
    for left, _right in match.matched:
        kind = "frozen" if fix_round == 0 else classify(left, frozen, closure)
        (late_confirmed if kind == "late" else confirmed).append(left)
    for raiser, issues in match.unmatched.items():
        confirmer = other(raiser)
        for issue in issues:
            kind = "frozen" if fix_round == 0 else classify(issue, frozen, closure)
            if kind == "late":
                flags.append({"judge": raiser, "reason": "one-sided major outside the change closure", "issue": issue.model_dump()})
                continue
            stance = confirmations.get(confirmer, {}).get(issue_key(issue))
            if stance is None:
                raise ValueError("decide_round called before every disputed issue was confirmed or refuted")
            if stance == "confirm":
                confirmed.append(issue)
            else:
                flags.append({"judge": raiser, "reason": f"refuted by {confirmer}", "issue": issue.model_dump()})
    if late_confirmed:
        return RoundDecision(
            "quarantine", "confirmed major outside the change closure", late_confirmed, audit_flags=flags
        )
    if not confirmed:
        return RoundDecision("accept", "no issue held by two keys", audit_flags=flags)
    new_frozen = list(frozen)
    for issue in confirmed:
        if not any(same_defect(issue, item) for item in new_frozen):
            new_frozen.append(issue)
    if fix_round >= MAX_FIX_ROUNDS:
        return RoundDecision(
            "quarantine", "confirmed issues remain after two fix rounds", confirmed, new_frozen, flags
        )
    return RoundDecision("fix", "issues held by two keys", confirmed, new_frozen, flags)


_COLLECTIONS = {
    "usecase": ("actors", "useCases", "relations", "constraints"),
    "class": ("classes", "relations", "constraints"),
}


def _elements(sample: dict[str, Any], diagram: str) -> dict[str, dict[str, Any]]:
    value = sample.get(diagram) or {}
    return {
        str(item["id"]): item
        for collection in _COLLECTIONS[diagram]
        for item in value.get(collection) or []
        if isinstance(item, dict) and "id" in item
    }


def change_closure(before: dict[str, Any], after: dict[str, Any]) -> frozenset[str]:
    """Elements the fix changed plus everything attached to them (relations, constraints, enum users)."""

    closure: set[str] = set()
    for diagram in ("usecase", "class"):
        old, new = _elements(before, diagram), _elements(after, diagram)
        changed = {
            element_id
            for element_id in set(old) | set(new)
            if json.dumps(old.get(element_id), sort_keys=True) != json.dumps(new.get(element_id), sort_keys=True)
        }
        attached = set(changed)
        for elements in (old, new):
            for element_id, item in elements.items():
                if item.get("from") in changed or item.get("to") in changed or item.get("target") in changed:
                    attached.add(element_id)
        if diagram == "class":
            changed_enum_names = {
                str(item.get("name"))
                for element_id, item in list(old.items()) + list(new.items())
                if element_id in changed and item.get("kind") == "enum"
            }
            for elements in (old, new):
                for element_id, item in elements.items():
                    types = {str(attribute.get("type", "")) for attribute in item.get("attributes") or []}
                    if any(name and (name in value) for name in changed_enum_names for value in types):
                        attached.add(element_id)
        closure.update(f"{diagram}:{element_id}" for element_id in attached)
    return frozenset(closure)


__all__ = [
    "CriticalOutcome",
    "JUDGES",
    "MAX_FIX_ROUNDS",
    "RoundDecision",
    "RoundMatch",
    "change_closure",
    "classify",
    "critical_outcome",
    "decide_round",
    "disputed_for_confirmation",
    "element_targets",
    "issue_key",
    "match_round",
    "other",
    "same_defect",
    "strong_match",
]
