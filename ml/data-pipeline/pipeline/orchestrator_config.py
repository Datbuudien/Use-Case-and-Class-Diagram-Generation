"""Fail-closed configuration for the pipeline-v1 orchestrator."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class StrictConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RunWindow(StrictConfig):
    dailyCap: int = Field(ge=1, le=10000)
    windowStart: str
    windowEnd: str

    @field_validator("windowStart", "windowEnd")
    @classmethod
    def clock_value(cls, value: str) -> str:
        parts = value.split(":")
        if len(parts) != 2 or not all(part.isdigit() for part in parts):
            raise ValueError("run-window time must be HH:MM")
        hour, minute = map(int, parts)
        if not 0 <= hour <= 23 or not 0 <= minute <= 59:
            raise ValueError("run-window time must be HH:MM")
        return f"{hour:02d}:{minute:02d}"


class JudgeWindows(StrictConfig):
    timezone: str
    codex: RunWindow
    claude: RunWindow


class PhaseConfig(StrictConfig):
    p1ReviewedSources: Literal[300]
    disagreementMax: float = Field(ge=0, le=1)
    canaryRecallMin: float = Field(ge=0, le=1)
    auditErrorMax: float = Field(ge=0, le=1)
    rollingWindow: Literal[100]
    secondaryRandomRate: float = Field(gt=0, lt=1)
    # "count": enter P2 once p1ReviewedSources are dual-reviewed and never revert (owner rule 2026-09-30: AI review
    # cannot be perfect; disagreement, canary and audit figures are reported only). "metrics": the original health gate.
    p2Gate: Literal["metrics", "count"] = "metrics"


class AuditConfig(StrictConfig):
    rate: float = Field(gt=0, lt=1)
    seed: str = Field(min_length=1)


class CalibrationGate(StrictConfig):
    round1RecallMin: float = Field(ge=0, le=1)
    finalRecallMin: float = Field(ge=0, le=1)
    finalCleanAcceptMin: float = Field(ge=0, le=1)


class CanaryConfig(StrictConfig):
    bankSize: int = Field(ge=1)
    defectCount: int = Field(ge=1)
    cleanCount: int = Field(ge=1)
    mixRate: float = Field(gt=0, lt=1)
    seed: str = Field(min_length=1)
    gate: CalibrationGate

    @model_validator(mode="after")
    def counts_match(self) -> "CanaryConfig":
        if self.defectCount + self.cleanCount != self.bankSize:
            raise ValueError("canary defect/clean counts must equal bankSize")
        return self


class LanguageWeights(StrictConfig):
    en: float = Field(gt=0, lt=1)
    vi: float = Field(gt=0, lt=1)

    @model_validator(mode="after")
    def sum_to_one(self) -> "LanguageWeights":
        if abs(self.en + self.vi - 1.0) > 1e-9:
            raise ValueError("language weights must sum to one")
        return self


class OrchestratorConfig(StrictConfig):
    version: Literal[1]
    batchSize: int = Field(ge=1, le=20)
    runSeed: str = Field(min_length=1)
    privateRootEnv: str = Field(min_length=1)
    reservedTestDomains: list[str]
    languages: LanguageWeights
    phase: PhaseConfig
    audit: AuditConfig
    canaries: CanaryConfig
    judges: JudgeWindows

    @model_validator(mode="after")
    def reserved_domains(self) -> "OrchestratorConfig":
        if len(self.reservedTestDomains) != 2 or len(set(self.reservedTestDomains)) != 2:
            raise ValueError("exactly two distinct test-only domains are required")
        return self


def load_orchestrator_config(path: Path) -> OrchestratorConfig:
    with path.open(encoding="utf-8") as handle:
        return OrchestratorConfig.model_validate(yaml.safe_load(handle))


__all__ = ["OrchestratorConfig", "RunWindow", "load_orchestrator_config"]
