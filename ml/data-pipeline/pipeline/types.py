"""Shared typed records for provider calls, routing and persisted lineage."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class ModelRole(StrEnum):
    REQUIREMENTS = "requirements"
    STRUCTURED_IR = "structured_ir"
    REPAIR = "repair"
    JUDGE_SCREEN = "judge_screen"
    JUDGE = "judge"
    IR_FALLBACK = "ir_fallback"


class Capability(StrEnum):
    TEXT = "text"
    STRUCTURED_OUTPUT = "structured_output"


class ProviderState(StrEnum):
    READY = "READY"
    COOLDOWN = "COOLDOWN"
    EXHAUSTED_TODAY = "EXHAUSTED_TODAY"
    DISABLED = "DISABLED"


class QuotaScope(StrEnum):
    MINUTE = "minute"
    DAY = "day"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class GenerationRequest:
    job_id: str
    parent_id: str | None
    task: str
    messages: list[dict[str, str]]
    response_schema: dict[str, Any] | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    temperature: float = 0.0
    max_output_tokens: int = 8192


@dataclass(frozen=True)
class ProviderResponse:
    text: str
    model_version: str
    prompt_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    finish_reason: str | None


@dataclass(frozen=True)
class HealthResult:
    model_id: str
    ok: bool
    status_code: int | None
    detail: str


@dataclass(frozen=True)
class AttemptRecord:
    attemptId: str
    jobId: str
    parentId: str | None
    task: str
    role: str
    provider: str
    modelId: str
    modelVersion: str | None
    finishReason: str | None
    promptHash: str
    schemaHash: str | None
    inputHash: str
    outputHash: str | None
    status: str
    promptTokens: int | None
    outputTokens: int | None
    totalTokens: int | None
    latencyMs: int
    stateBefore: str
    stateAfter: str
    errors: list[dict[str, Any]]
    retryReason: str | None
    fallbackReason: str | None
    occurredAt: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


@dataclass(frozen=True)
class RoutedResponse:
    response: ProviderResponse
    provider: str
    model_id: str
    attempts: list[AttemptRecord]


class ProviderError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retry_after_seconds: float | None = None,
        quota_scope: QuotaScope = QuotaScope.UNKNOWN,
        detail: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds
        self.quota_scope = quota_scope
        self.detail = detail or {}


class RoutingError(RuntimeError):
    def __init__(self, message: str, attempts: list[AttemptRecord] | None = None) -> None:
        super().__init__(message)
        self.attempts = attempts or []


class RoutingDeferred(RoutingError):
    def __init__(
        self,
        message: str,
        *,
        retry_after_seconds: float,
        attempts: list[AttemptRecord] | None = None,
    ) -> None:
        super().__init__(message, attempts)
        self.retry_after_seconds = retry_after_seconds


class RoutingUnavailable(RoutingError):
    pass
