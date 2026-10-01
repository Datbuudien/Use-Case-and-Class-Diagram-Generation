"""Opaque review packets, strict rubric-v1 (1.3.0) verdicts and two-key confirmation contracts."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Literal

from pydantic import BaseModel, ConfigDict, Field

from uml_schema.prompts import modelling_policy

from .agent_assets import stable_json
from .provenance import digest
from .validation import strict_json_object


RubricCode = Literal["R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8"]
RejectReason = Literal["none", "seed_mismatch", "incoherent_requirements", "unusable_sample"]
RUBRIC_VERSION = "1.3.0"
CONFIRMATION_VERSION = "1.0.0"
# Only an unrepairable sample may be rejected; everything else is sent back for a fix.
REJECT_REASONS = frozenset({"seed_mismatch", "incoherent_requirements", "unusable_sample"})
TARGET_PATTERN = r"^((usecase|class):[a-z]+[0-9]+|requirements|seed)$"
CLAUSE_LINE = re.compile(r"^- `(R[1-8]\.[0-9]+)`", re.MULTILINE)
MIN_QUOTE_WORDS = 3


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class VerdictScores(StrictModel):
    R1: int = Field(ge=1, le=5)
    R2: int = Field(ge=1, le=5)
    R3: int = Field(ge=1, le=5)
    R4: int = Field(ge=1, le=5)
    R5: int = Field(ge=1, le=5)
    R6: int = Field(ge=1, le=5)
    R7: int = Field(ge=1, le=5)
    R8: int = Field(ge=1, le=5)


class VerdictIssue(StrictModel):
    severity: Literal["critical", "major", "minor"]
    rubric: RubricCode
    clause: str = Field(pattern=r"^R[1-8]\.[0-9]+$")
    diagram: Literal["usecase", "class", "requirements"]
    targets: list[str] = Field(default_factory=list)
    element: str = Field(min_length=1)
    problem: str = Field(min_length=1)
    fix: str = Field(min_length=1)


class Verdict(StrictModel):
    rubricVersion: Literal["1.3.0"]
    packetId: str = Field(pattern=r"^rv-[0-9a-f]{16,64}$")
    decision: Literal["accept", "fix", "reject"]
    rejectReason: RejectReason
    scores: VerdictScores
    issues: list[VerdictIssue]
    confidence: Literal["high", "medium", "low"]


class ConfirmationEvidence(StrictModel):
    kind: Literal["requirement_quote", "rubric_clause", "golden_convention"]
    ref: str = Field(min_length=1)


class ConfirmationResponse(StrictModel):
    issueId: str = Field(pattern=r"^d[0-9]+$")
    stance: Literal["confirm", "refute"]
    evidence: list[ConfirmationEvidence]
    reason: str = Field(min_length=1)


class Confirmation(StrictModel):
    confirmationVersion: Literal["1.0.0"]
    packetId: str = Field(pattern=r"^cf-[0-9a-f]{16,64}$")
    responses: list[ConfirmationResponse]


@dataclass(frozen=True)
class ReviewPacket:
    value: dict[str, Any]
    content_hash: str

    @property
    def packet_id(self) -> str:
        return str(self.value["packetId"])

    def json(self) -> str:
        return stable_json(self.value)


@dataclass(frozen=True)
class ReviewReferences:
    """Hashed asset vocabularies a verdict or confirmation may cite."""

    clause_ids: frozenset[str]
    convention_ids: frozenset[str]


def rubric_clause_ids(rubric_text: str) -> frozenset[str]:
    return frozenset(CLAUSE_LINE.findall(rubric_text))


def build_review_packet(
    *,
    seed: dict[str, str],
    requirements: str,
    usecase: dict[str, Any],
    class_diagram: dict[str, Any],
    usecase_plantuml: str,
    class_plantuml: str,
) -> ReviewPacket:
    required_seed = {"domain", "size", "style", "language"}
    if set(seed) != required_seed or any(not isinstance(seed[key], str) or not seed[key] for key in required_seed):
        raise ValueError("review seed must contain only nonblank domain/size/style/language")
    core = {
        "seed": {key: seed[key] for key in ("domain", "size", "style", "language")},
        "requirements": requirements,
        "usecase": usecase,
        "class": class_diagram,
        "plantuml": {"usecase": usecase_plantuml, "class": class_plantuml},
        "modellingPolicy": modelling_policy(),
    }
    packet_id = "rv-" + digest({"packet-v1": core})[:24]
    value = {"packetId": packet_id, **core}
    return ReviewPacket(value=value, content_hash=digest(value))


def packet_targets(packet_value: dict[str, Any]) -> frozenset[str]:
    """Every target a verdict about this review packet may cite."""

    targets = {"requirements", "seed"}
    for diagram, collections in (
        ("usecase", ("actors", "useCases", "relations", "constraints")),
        ("class", ("classes", "relations", "constraints")),
    ):
        value = packet_value.get(diagram) or {}
        for collection in collections:
            for item in value.get(collection) or []:
                if isinstance(item, dict) and isinstance(item.get("id"), str):
                    targets.add(f"{diagram}:{item['id']}")
    return frozenset(targets)


def parse_and_normalize_verdict(
    raw: str,
    *,
    packet_id: str,
    packet: ReviewPacket | None = None,
    references: ReviewReferences | None = None,
) -> Verdict:
    parsed = strict_json_object(raw)
    verdict = Verdict.model_validate(parsed)
    if verdict.packetId != packet_id:
        raise ValueError(f"verdict packetId {verdict.packetId!r} does not match {packet_id!r}")
    if packet is not None or references is not None:
        validate_verdict_references(
            verdict,
            known_targets=packet_targets(packet.value) if packet is not None else None,
            references=references,
        )
    decision = derive_decision(verdict)
    if decision != verdict.decision:
        verdict = verdict.model_copy(update={"decision": decision})
    return verdict


def validate_verdict_references(
    verdict: Verdict,
    *,
    known_targets: frozenset[str] | None,
    references: ReviewReferences | None,
) -> None:
    """Structural checks only: cited clauses and targets must exist; semantics stay with the judges."""

    for issue in verdict.issues:
        if not issue.clause.startswith(issue.rubric + "."):
            raise ValueError(f"clause {issue.clause} does not belong to rubric {issue.rubric}")
        if references is not None and issue.clause not in references.clause_ids:
            raise ValueError(f"unknown rubric clause {issue.clause}")
        if len(set(issue.targets)) != len(issue.targets):
            raise ValueError(f"duplicate targets in {issue.clause} issue")
        for target in issue.targets:
            if not re.fullmatch(TARGET_PATTERN, target):
                raise ValueError(f"malformed target {target!r}")
            if known_targets is not None and target not in known_targets:
                raise ValueError(f"target {target!r} is not an element of the packet")


# Evidence a critical issue must carry for each reject reason (rubric 1.3.0).
REASON_EVIDENCE: dict[str, Callable[[VerdictIssue], bool]] = {
    "seed_mismatch": lambda issue: issue.rubric == "R8",
    "incoherent_requirements": lambda issue: issue.diagram == "requirements",
    "unusable_sample": lambda issue: issue.diagram in {"usecase", "class"} and issue.rubric in {"R1", "R6"},
}


def validate_verdict_evidence(verdict: Verdict) -> None:
    """Reject internally inconsistent verdicts; the adapter retries once, then records judge_error.

    - every score below 4 needs a major or critical issue with the same rubric code;
    - a critical issue needs a rejectReason, and that reason needs a matching critical issue;
    - without a critical issue the rejectReason must be ``none``.
    """

    blocking = {issue.rubric for issue in verdict.issues if issue.severity in {"critical", "major"}}
    unbacked = sorted(code for code, score in verdict.scores.model_dump().items() if score < 4 and code not in blocking)
    if unbacked:
        raise ValueError(f"score below 4 without a major/critical issue for {', '.join(unbacked)}")
    critical = [issue for issue in verdict.issues if issue.severity == "critical"]
    if not critical:
        if verdict.rejectReason != "none":
            raise ValueError(f"rejectReason {verdict.rejectReason!r} requires a critical issue")
        return
    if verdict.rejectReason == "none":
        raise ValueError("a critical issue requires a rejectReason")
    if not any(REASON_EVIDENCE[verdict.rejectReason](issue) for issue in critical):
        raise ValueError(f"rejectReason {verdict.rejectReason!r} is not backed by a matching critical issue")


def derive_decision(verdict: Verdict) -> Literal["accept", "fix", "reject"]:
    """Rubric 1.3.0: decide from validated evidence only, never from the judge's own label.

    A valid critical issue (with its matching rejectReason) means reject; otherwise a major
    issue means fix; otherwise accept. Invalid evidence raises ValueError.
    """

    validate_verdict_evidence(verdict)
    severities = {issue.severity for issue in verdict.issues}
    if "critical" in severities:
        return "reject"
    if "major" in severities:
        return "fix"
    return "accept"


def build_confirmation_packet(review: ReviewPacket, disputed: Iterable[VerdictIssue]) -> tuple[ReviewPacket, dict[str, VerdictIssue]]:
    """One packet per confirming judge holding every disputed issue; issue IDs are d1, d2, ..."""

    issues = list(disputed)
    if not issues:
        raise ValueError("a confirmation packet needs at least one disputed issue")
    by_id = {f"d{index}": issue for index, issue in enumerate(issues, start=1)}
    core = {
        "review": review.value,
        "disputedIssues": [{"issueId": issue_id, **issue.model_dump()} for issue_id, issue in by_id.items()],
    }
    packet_id = "cf-" + digest({"confirmation-v1": core})[:24]
    value = {"packetId": packet_id, **core}
    return ReviewPacket(value=value, content_hash=digest(value)), by_id


def _normalize_quote(text: str) -> str:
    return " ".join(text.casefold().split())


def parse_confirmation(
    raw: str,
    *,
    packet: ReviewPacket,
    references: ReviewReferences,
) -> Confirmation:
    """Validate a confirm/refute answer; evidence is checked for existence, never for meaning."""

    confirmation = Confirmation.model_validate(strict_json_object(raw))
    if confirmation.packetId != packet.packet_id:
        raise ValueError(f"confirmation packetId {confirmation.packetId!r} does not match {packet.packet_id!r}")
    expected = [str(row["issueId"]) for row in packet.value["disputedIssues"]]
    answered = [response.issueId for response in confirmation.responses]
    if sorted(answered) != sorted(expected) or len(set(answered)) != len(answered):
        raise ValueError("every disputed issue must be answered exactly once")
    requirements = _normalize_quote(str(packet.value["review"]["requirements"]))
    for response in confirmation.responses:
        if response.stance == "refute" and not response.evidence:
            raise ValueError(f"refutation of {response.issueId} needs evidence")
        for evidence in response.evidence:
            if evidence.kind == "requirement_quote":
                quote = _normalize_quote(evidence.ref)
                if len(quote.split()) < MIN_QUOTE_WORDS or quote not in requirements:
                    raise ValueError(f"{response.issueId}: requirement quote is not verbatim in the packet")
            elif evidence.kind == "rubric_clause":
                if evidence.ref not in references.clause_ids:
                    raise ValueError(f"{response.issueId}: unknown rubric clause {evidence.ref}")
            elif evidence.ref not in references.convention_ids:
                raise ValueError(f"{response.issueId}: unknown golden convention {evidence.ref}")
    return confirmation


def canonical_verdict(verdict: Verdict) -> str:
    return json.dumps(
        verdict.model_dump(),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


__all__ = [
    "CONFIRMATION_VERSION",
    "Confirmation",
    "ConfirmationEvidence",
    "ConfirmationResponse",
    "REASON_EVIDENCE",
    "REJECT_REASONS",
    "RUBRIC_VERSION",
    "ReviewPacket",
    "ReviewReferences",
    "Verdict",
    "VerdictIssue",
    "VerdictScores",
    "build_confirmation_packet",
    "build_review_packet",
    "canonical_verdict",
    "derive_decision",
    "packet_targets",
    "parse_and_normalize_verdict",
    "parse_confirmation",
    "rubric_clause_ids",
    "validate_verdict_evidence",
    "validate_verdict_references",
]
