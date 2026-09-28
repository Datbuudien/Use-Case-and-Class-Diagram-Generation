"""Opaque review packets and strict rubric-v1 verdict normalization."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from uml_schema.prompts import modelling_policy

from .agent_assets import stable_json
from .provenance import digest
from .validation import strict_json_object


RubricCode = Literal["R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8"]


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
    diagram: Literal["usecase", "class", "requirements"]
    element: str = Field(min_length=1)
    problem: str = Field(min_length=1)
    fix: str = Field(min_length=1)


class Verdict(StrictModel):
    rubricVersion: Literal["1.0.0"]
    packetId: str = Field(pattern=r"^rv-[0-9a-f]{16,64}$")
    decision: Literal["accept", "fix", "reject"]
    scores: VerdictScores
    issues: list[VerdictIssue]
    confidence: Literal["high", "medium", "low"]


@dataclass(frozen=True)
class ReviewPacket:
    value: dict[str, Any]
    content_hash: str

    @property
    def packet_id(self) -> str:
        return str(self.value["packetId"])

    def json(self) -> str:
        return stable_json(self.value)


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


def parse_and_normalize_verdict(raw: str, *, packet_id: str) -> Verdict:
    parsed = strict_json_object(raw)
    verdict = Verdict.model_validate(parsed)
    if verdict.packetId != packet_id:
        raise ValueError(f"verdict packetId {verdict.packetId!r} does not match {packet_id!r}")
    if verdict.decision == "accept" and (
        min(verdict.scores.model_dump().values()) < 4
        or any(issue.severity in {"critical", "major"} for issue in verdict.issues)
    ):
        verdict = verdict.model_copy(update={"decision": "fix"})
    return verdict


def canonical_verdict(verdict: Verdict) -> str:
    return json.dumps(
        verdict.model_dump(),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


__all__ = [
    "ReviewPacket",
    "Verdict",
    "VerdictIssue",
    "VerdictScores",
    "build_review_packet",
    "canonical_verdict",
    "parse_and_normalize_verdict",
]
