"""What each model call costs: the quota check before it, the quota charge and the `usage.recorded` event after it.

One event per call whatever came of it — accepted, sent to repair, rejected, too large, timed out, failed, answered
from cache — because these are the numbers of the thesis's operations table (latency p50/p95, tokens, repair rate,
cache hit rate). A cache hit is announced but not charged.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.db.repository import StepRecord
from app.domain.job import StepOutcome
from app.pipeline.base import JobInput
from app.usage.events import Events
from app.usage.quota import Quota


@dataclass(frozen=True)
class Prices:
    """Reference prices in USD per million tokens, for what the local model would have cost as a commercial API
    (default: Gemini 2.5 Flash, the fallback). Configured with NOTIONAL_PRICE_IN/OUT_PER_MTOK."""

    in_per_mtok: float
    out_per_mtok: float

    def notional(self, tokens_in: int, tokens_out: int) -> float:
        return round((tokens_in * self.in_per_mtok + tokens_out * self.out_per_mtok) / 1_000_000, 8)


def _status(outcome: str | None) -> str:
    if outcome == StepOutcome.TIMEOUT.value:
        return "timeout"
    if outcome == StepOutcome.ERROR.value:
        return "error"
    return "ok"


class Meter:
    def __init__(self, quota: Quota, events: Events, prices: Prices) -> None:
        self._quota = quota
        self._events = events
        self._prices = prices

    async def check(self, job: JobInput) -> None:
        """Raises QuotaExceeded."""

        await self._quota.ensure(job.user_id)

    async def record(self, job: JobInput, step: StepRecord) -> None:
        await self.record_call(job.user_id, job.project_id, step, job_id=job.id)

    async def record_call(
        self, user_id: UUID, project_id: UUID, step: StepRecord, *, job_id: UUID | None = None
    ) -> None:
        """A model call outside a job (the requirements writer): same charge, same event, `jobId` null."""

        if not step.cache_hit:
            await self._quota.consume(user_id, step.tokens_in + step.tokens_out)
        await self._events.publish("usage.recorded", call_payload(user_id, project_id, job_id, step, self._prices))


def usage_payload(job: JobInput, step: StepRecord, prices: Prices) -> dict[str, Any]:
    return call_payload(job.user_id, job.project_id, job.id, step, prices)


def call_payload(
    user_id: UUID, project_id: UUID, job_id: UUID | None, step: StepRecord, prices: Prices
) -> dict[str, Any]:
    return {
        "userId": str(user_id),
        "projectId": str(project_id),
        "jobId": str(job_id) if job_id is not None else None,
        "step": step.step,
        "attempt": step.attempt,
        "requestedModel": step.requested_model,
        "model": step.model,
        "tokensIn": step.tokens_in,
        "tokensOut": step.tokens_out,
        "costUsd": step.cost_usd,
        # Nothing was spent on a cached answer, notionally or otherwise.
        "notionalCostUsd": 0.0 if step.cache_hit else prices.notional(step.tokens_in, step.tokens_out),
        "latencyMs": step.latency_ms,
        "status": _status(step.outcome),
        "cacheHit": step.cache_hit,
        "errorCode": step.error_code,
        # Additions to the schema in WEB_ARCHITECTURE §7: what became of the answer, and whether the fallback gave it.
        "outcome": step.outcome,
        "fallback": step.fallback,
    }
