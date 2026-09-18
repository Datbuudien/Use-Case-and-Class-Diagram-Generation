"""Capability-aware deterministic routing with explicit quota/state semantics."""

from __future__ import annotations

import hashlib
import json
import math
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Awaitable, Callable
from zoneinfo import ZoneInfo

from tenacity import AsyncRetrying, retry_if_exception, stop_after_attempt, wait_exponential

from .config import ModelConfig, RegistryConfig
from .provider import Provider
from .types import (
    AttemptRecord,
    GenerationRequest,
    HealthResult,
    ModelRole,
    ProviderError,
    ProviderState,
    QuotaScope,
    RoutedResponse,
    RoutingDeferred,
    RoutingUnavailable,
)


def _stable_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _hash(value: object) -> str:
    text = value if isinstance(value, str) else _stable_json(value)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass
class QuotaTracker:
    config: ModelConfig
    reserve_ratio: float
    reset_timezone: ZoneInfo
    minute_requests: deque[datetime] = field(default_factory=deque)
    minute_tokens: deque[tuple[datetime, int]] = field(default_factory=deque)
    day_key: str | None = None
    day_requests: int = 0

    def _purge(self, now: datetime) -> None:
        cutoff = now - timedelta(seconds=60)
        while self.minute_requests and self.minute_requests[0] <= cutoff:
            self.minute_requests.popleft()
        while self.minute_tokens and self.minute_tokens[0][0] <= cutoff:
            self.minute_tokens.popleft()
        key = now.astimezone(self.reset_timezone).date().isoformat()
        if key != self.day_key:
            self.day_key = key
            self.day_requests = 0

    def _cap(self, value: int) -> int:
        return max(1, math.floor(value * self.reserve_ratio)) if value > 0 else 0

    def block_reason(self, now: datetime, estimated_tokens: int) -> str | None:
        self._purge(now)
        quota = self.config.quota
        if self.day_requests + 1 > self._cap(quota.rpd):
            return "rpd"
        if len(self.minute_requests) + 1 > self._cap(quota.rpm):
            return "rpm"
        used_tokens = sum(tokens for _, tokens in self.minute_tokens)
        if used_tokens + max(1, estimated_tokens) > self._cap(quota.tpm):
            return "tpm"
        return None

    def record(self, now: datetime, tokens: int) -> None:
        self._purge(now)
        self.minute_requests.append(now)
        self.minute_tokens.append((now, max(1, tokens)))
        self.day_requests += 1


@dataclass
class ModelRuntime:
    config: ModelConfig
    quota: QuotaTracker
    state: ProviderState
    state_reason: str | None = None
    cooldown_until: datetime | None = None


class ModelRegistry:
    def __init__(self, config: RegistryConfig, *, now: Callable[[], datetime] | None = None) -> None:
        self.config = config
        self._now = now or (lambda: datetime.now(timezone.utc))
        reset_timezone = ZoneInfo(config.resetTimezone)
        self.models: dict[str, ModelRuntime] = {}
        for model in config.models:
            state = ProviderState.READY if model.enabled else ProviderState.DISABLED
            self.models[model.id] = ModelRuntime(
                config=model,
                quota=QuotaTracker(model, config.reserveRatio, reset_timezone),
                state=state,
                state_reason=model.disabledReason,
            )

    def now(self) -> datetime:
        value = self._now()
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)

    def transition(
        self,
        model_id: str,
        state: ProviderState,
        reason: str,
        *,
        retry_after_seconds: float | None = None,
    ) -> None:
        runtime = self.models[model_id]
        runtime.state = state
        runtime.state_reason = reason
        runtime.cooldown_until = (
            self.now() + timedelta(seconds=max(0.0, retry_after_seconds or 60.0))
            if state == ProviderState.COOLDOWN
            else None
        )

    def disable_provider(self, reason: str) -> None:
        for model_id, runtime in self.models.items():
            if runtime.state != ProviderState.DISABLED:
                self.transition(model_id, ProviderState.DISABLED, reason)

    def refresh(self) -> None:
        now = self.now()
        for runtime in self.models.values():
            if runtime.state == ProviderState.COOLDOWN and runtime.cooldown_until and now >= runtime.cooldown_until:
                runtime.state = ProviderState.READY
                runtime.state_reason = None
                runtime.cooldown_until = None
            if runtime.state == ProviderState.EXHAUSTED_TODAY:
                old_key = runtime.quota.day_key
                runtime.quota._purge(now)
                if old_key is not None and runtime.quota.day_key != old_key:
                    runtime.state = ProviderState.READY
                    runtime.state_reason = None

    def state_snapshot(self) -> list[dict[str, object]]:
        self.refresh()
        return [
            {
                "modelId": model_id,
                "state": runtime.state.value,
                "reason": runtime.state_reason,
                "cooldownUntil": runtime.cooldown_until.isoformat() if runtime.cooldown_until else None,
            }
            for model_id, runtime in sorted(self.models.items())
        ]

    def ordered_candidates(self, role: ModelRole, job_id: str, estimated_tokens: int) -> list[ModelRuntime]:
        self.refresh()
        now = self.now()
        candidates: list[ModelRuntime] = []
        for runtime in self.models.values():
            if role not in runtime.config.roles or runtime.state != ProviderState.READY:
                continue
            reason = runtime.quota.block_reason(now, estimated_tokens)
            if reason == "rpd":
                self.transition(runtime.config.id, ProviderState.EXHAUSTED_TODAY, "local 90% RPD reserve reached")
                continue
            if reason in {"rpm", "tpm"}:
                self.transition(runtime.config.id, ProviderState.COOLDOWN, f"local 90% {reason.upper()} reserve reached")
                continue
            candidates.append(runtime)
        if not candidates:
            return []
        candidates.sort(key=lambda item: (item.config.priority, item.config.id))
        best_priority = candidates[0].config.priority
        weighted = [item for item in candidates if item.config.priority == best_priority and item.config.weight > 0]
        if len(weighted) > 1:
            total = sum(item.config.weight for item in weighted)
            point = int(hashlib.sha256(job_id.encode("utf-8")).hexdigest(), 16) % total
            selected = weighted[-1]
            cursor = 0
            for item in weighted:
                cursor += item.config.weight
                if point < cursor:
                    selected = item
                    break
            candidates.remove(selected)
            candidates.insert(0, selected)
        return candidates


class ModelRouter:
    def __init__(
        self,
        registry: ModelRegistry,
        providers: dict[str, Provider],
        *,
        sleep: Callable[[float], Awaitable[None]] | None = None,
        wait_for_cooldown: bool = False,
    ) -> None:
        self.registry = registry
        self.providers = providers
        if registry.config.provider not in providers:
            raise ValueError(f"provider {registry.config.provider!r} is not configured")
        if sleep is None:
            import asyncio

            sleep = asyncio.sleep
        self._sleep = sleep
        self.wait_for_cooldown = wait_for_cooldown

    @staticmethod
    def _is_5xx(error: BaseException) -> bool:
        return isinstance(error, ProviderError) and error.status_code is not None and 500 <= error.status_code < 600

    def _attempt(
        self,
        *,
        request: GenerationRequest,
        role: ModelRole,
        runtime: ModelRuntime,
        sequence: int,
        started: float,
        state_before: ProviderState,
        response=None,
        error: ProviderError | None = None,
        retry_reason: str | None = None,
        fallback_reason: str | None = None,
    ) -> AttemptRecord:
        output = response.text if response is not None else None
        errors = []
        if error is not None:
            errors.append(
                {
                    "code": f"provider.http_{error.status_code}" if error.status_code else "provider.transport",
                    "message": str(error),
                    "quotaScope": error.quota_scope.value,
                }
            )
        model_version = response.model_version if response is not None else None
        attempt_id = _hash(
            {"job": request.job_id, "task": request.task, "model": runtime.config.id, "sequence": sequence}
        )[:24]
        return AttemptRecord(
            attemptId=attempt_id,
            jobId=request.job_id,
            parentId=request.parent_id,
            task=request.task,
            role=role.value,
            provider=self.registry.config.provider,
            modelId=runtime.config.id,
            modelVersion=model_version,
            finishReason=response.finish_reason if response is not None else None,
            promptHash=_hash(request.messages),
            schemaHash=_hash(request.response_schema) if request.response_schema is not None else None,
            inputHash=_hash(request.metadata),
            outputHash=_hash(output) if output is not None else None,
            status="accepted_response" if response is not None else "provider_error",
            promptTokens=response.prompt_tokens if response is not None else None,
            outputTokens=response.output_tokens if response is not None else None,
            totalTokens=response.total_tokens if response is not None else None,
            latencyMs=max(0, round((time.perf_counter() - started) * 1000)),
            stateBefore=state_before.value,
            stateAfter=runtime.state.value,
            errors=errors,
            retryReason=retry_reason,
            fallbackReason=fallback_reason,
        )

    async def health_check(self) -> list[HealthResult]:
        provider = self.providers[self.registry.config.provider]
        results: list[HealthResult] = []
        for model_id, runtime in self.registry.models.items():
            if not runtime.config.enabled:
                continue
            result = await provider.health(model_id)
            results.append(result)
            if result.ok:
                continue
            if result.status_code == 404:
                self.registry.transition(model_id, ProviderState.DISABLED, "health HTTP 404")
            elif result.status_code in {401, 403}:
                self.registry.disable_provider(f"health HTTP {result.status_code}")
                break
            elif result.status_code == 429:
                self.registry.transition(model_id, ProviderState.COOLDOWN, "health HTTP 429")
        return results

    async def route(
        self,
        role: ModelRole,
        request: GenerationRequest,
        *,
        estimated_tokens: int = 4096,
        _attempts: list[AttemptRecord] | None = None,
    ) -> RoutedResponse:
        attempts = list(_attempts or [])
        candidates = self.registry.ordered_candidates(role, request.job_id, estimated_tokens)
        if not candidates:
            cooldowns = [
                runtime
                for runtime in self.registry.models.values()
                if role in runtime.config.roles and runtime.state == ProviderState.COOLDOWN
            ]
            if cooldowns:
                now = self.registry.now()
                retry_after = min(
                    max(0.0, (runtime.cooldown_until - now).total_seconds())
                    for runtime in cooldowns
                    if runtime.cooldown_until is not None
                )
                if self.wait_for_cooldown:
                    await self._sleep(retry_after + 0.05)
                    return await self.route(
                        role,
                        request,
                        estimated_tokens=estimated_tokens,
                        _attempts=attempts,
                    )
                raise RoutingDeferred("all eligible models are cooling down", retry_after_seconds=retry_after)
            raise RoutingUnavailable(f"no READY model for role {role.value}")

        provider = self.providers[self.registry.config.provider]
        for runtime in candidates:
            last_error: ProviderError | None = None
            try:
                retryer = AsyncRetrying(
                    retry=retry_if_exception(self._is_5xx),
                    stop=stop_after_attempt(3),
                    wait=wait_exponential(multiplier=0.25, min=0.25, max=2),
                    sleep=self._sleep,
                    reraise=True,
                )
                async for retry_attempt in retryer:
                    with retry_attempt:
                        sequence = len(attempts) + 1
                        state_before = runtime.state
                        started = time.perf_counter()
                        try:
                            response = await provider.generate(runtime.config.id, request)
                        except ProviderError as error:
                            last_error = error
                            runtime.quota.record(self.registry.now(), estimated_tokens)
                            retry_reason = "http_5xx" if self._is_5xx(error) and sequence < 3 else None
                            attempts.append(
                                self._attempt(
                                    request=request,
                                    role=role,
                                    runtime=runtime,
                                    sequence=sequence,
                                    started=started,
                                    state_before=state_before,
                                    error=error,
                                    retry_reason=retry_reason,
                                )
                            )
                            raise
                        used_tokens = response.total_tokens or estimated_tokens
                        runtime.quota.record(self.registry.now(), used_tokens)
                        attempts.append(
                            self._attempt(
                                request=request,
                                role=role,
                                runtime=runtime,
                                sequence=sequence,
                                started=started,
                                state_before=state_before,
                                response=response,
                            )
                        )
                        return RoutedResponse(response, self.registry.config.provider, runtime.config.id, attempts)
            except ProviderError as error:
                last_error = error

            if last_error is None:
                continue
            status = last_error.status_code
            if status == 429 and last_error.quota_scope != QuotaScope.DAY:
                delay = last_error.retry_after_seconds or 60.0
                self.registry.transition(runtime.config.id, ProviderState.COOLDOWN, "provider RPM/TPM 429", retry_after_seconds=delay)
                attempts[-1] = AttemptRecord(
                    **{**attempts[-1].as_dict(), "stateAfter": ProviderState.COOLDOWN.value, "fallbackReason": "deferred_for_minute_quota"}
                )
                if self.wait_for_cooldown:
                    await self._sleep(delay + 0.05)
                    return await self.route(
                        role,
                        request,
                        estimated_tokens=estimated_tokens,
                        _attempts=attempts,
                    )
                raise RoutingDeferred(
                    "provider minute quota requires cooldown",
                    retry_after_seconds=delay,
                    attempts=attempts,
                )
            if status == 429 and last_error.quota_scope == QuotaScope.DAY:
                self.registry.transition(runtime.config.id, ProviderState.EXHAUSTED_TODAY, "provider RPD exhausted")
                reason = "daily_quota_exhausted"
            elif status == 404:
                self.registry.transition(runtime.config.id, ProviderState.DISABLED, "provider HTTP 404")
                reason = "model_unavailable"
            elif status in {401, 403}:
                self.registry.disable_provider(f"provider HTTP {status}")
                reason = "provider_auth_stopped"
            elif status is not None and 500 <= status < 600:
                self.registry.transition(
                    runtime.config.id,
                    ProviderState.COOLDOWN,
                    "provider 5xx retries exhausted",
                    retry_after_seconds=self.registry.config.failureCooldownSeconds,
                )
                reason = "5xx_retries_exhausted"
            elif status is None:
                self.registry.transition(
                    runtime.config.id,
                    ProviderState.COOLDOWN,
                    "provider transport failure",
                    retry_after_seconds=self.registry.config.failureCooldownSeconds,
                )
                reason = "transport_error"
            else:
                self.registry.transition(runtime.config.id, ProviderState.DISABLED, f"provider HTTP {status}")
                reason = "non_retryable_provider_error"
            if attempts:
                attempts[-1] = AttemptRecord(
                    **{
                        **attempts[-1].as_dict(),
                        "stateAfter": runtime.state.value,
                        "fallbackReason": reason,
                    }
                )
            if status in {401, 403}:
                break

        raise RoutingUnavailable(f"all candidates failed for role {role.value}", attempts)
