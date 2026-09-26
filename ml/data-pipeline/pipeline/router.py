"""Capability-aware deterministic routing with explicit quota/state semantics."""

from __future__ import annotations

import hashlib
import json
import math
import time
import uuid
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
        self._on_change: Callable[[dict[str, object]], None] | None = None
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

    def set_on_change(self, callback: Callable[[dict[str, object]], None] | None) -> None:
        """Persist a credential-free state snapshot after every state/usage change."""

        self._on_change = callback

    def _notify_change(self) -> None:
        if self._on_change is not None:
            self._on_change(self.export_state())

    def _quota_identity(self) -> str:
        """Identify the quota pool independently of pilot-only role/weight changes."""

        return _hash(
            {
                "provider": self.config.provider,
                "reserveRatio": self.config.reserveRatio,
                "resetTimezone": self.config.resetTimezone,
                "models": {
                    model_id: runtime.config.quota.model_dump()
                    for model_id, runtime in sorted(self.models.items())
                },
            }
        )

    def export_state(self) -> dict[str, object]:
        """Serializable state for a shared, ignored quota checkpoint.

        Callers must persist this after provider attempts and before restarting.
        It contains no credentials or request/output content.
        """

        self.refresh()
        return {
            "version": 1,
            "quotaIdentity": self._quota_identity(),
            "models": {
                model_id: {
                    # A pilot may temporarily mask a model in its config. Do
                    # not persist that mask as a provider-level 404/disabled
                    # state and poison the next pilot's shared quota pool.
                    "state": (
                        ProviderState.READY.value
                        if not runtime.config.enabled
                        and runtime.state == ProviderState.DISABLED
                        and runtime.state_reason == runtime.config.disabledReason
                        else runtime.state.value
                    ),
                    "reason": (
                        None
                        if not runtime.config.enabled
                        and runtime.state == ProviderState.DISABLED
                        and runtime.state_reason == runtime.config.disabledReason
                        else runtime.state_reason
                    ),
                    "cooldownUntil": runtime.cooldown_until.isoformat() if runtime.cooldown_until else None,
                    "dayKey": runtime.quota.day_key,
                    "dayRequests": runtime.quota.day_requests,
                    "minuteRequests": [item.isoformat() for item in runtime.quota.minute_requests],
                    "minuteTokens": [
                        [timestamp.isoformat(), tokens]
                        for timestamp, tokens in runtime.quota.minute_tokens
                    ],
                }
                for model_id, runtime in sorted(self.models.items())
            },
        }

    def restore_state(self, snapshot: dict[str, object]) -> None:
        """Restore quota/cooldown conservatively; never revive config-disabled models."""

        if snapshot.get("version") != 1 or snapshot.get("quotaIdentity") != self._quota_identity():
            raise ValueError("quota checkpoint version or configured quota pool differs")
        saved_models = snapshot.get("models")
        if not isinstance(saved_models, dict) or set(saved_models) != set(self.models):
            raise ValueError("quota checkpoint model set differs")

        def timestamp(value: object) -> datetime:
            if not isinstance(value, str):
                raise ValueError("quota checkpoint timestamp must be text")
            parsed = datetime.fromisoformat(value)
            if parsed.tzinfo is None:
                raise ValueError("quota checkpoint timestamp must include timezone")
            return parsed

        # Validate the entire checkpoint before mutating any runtime.
        restored: dict[str, tuple[ProviderState, str | None, datetime | None, str | None, int, deque[datetime], deque[tuple[datetime, int]]]] = {}
        for model_id, value in saved_models.items():
            if not isinstance(value, dict):
                raise ValueError("quota checkpoint model state must be an object")
            state = ProviderState(value["state"])
            reason = value.get("reason")
            until = timestamp(value["cooldownUntil"]) if value.get("cooldownUntil") else None
            day_key = value.get("dayKey")
            day_requests = value["dayRequests"]
            minute_requests = deque(timestamp(item) for item in value["minuteRequests"])
            minute_tokens = deque(
                (timestamp(item[0]), item[1]) for item in value["minuteTokens"]
            )
            if (
                (reason is not None and not isinstance(reason, str))
                or (day_key is not None and not isinstance(day_key, str))
                or not isinstance(day_requests, int)
                or day_requests < 0
                or any(not isinstance(count, int) or count < 0 for _, count in minute_tokens)
                or (state == ProviderState.COOLDOWN and until is None)
            ):
                raise ValueError("quota checkpoint contains invalid values")
            restored[model_id] = (state, reason, until, day_key, day_requests, minute_requests, minute_tokens)

        for model_id, (state, reason, until, day_key, day_requests, minute_requests, minute_tokens) in restored.items():
            runtime = self.models[model_id]
            runtime.state = state
            runtime.state_reason = reason
            runtime.cooldown_until = until
            runtime.quota.day_key = day_key
            runtime.quota.day_requests = day_requests
            runtime.quota.minute_requests = minute_requests
            runtime.quota.minute_tokens = minute_tokens
        self.refresh()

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
        self._notify_change()

    def record_usage(self, model_id: str, tokens: int) -> None:
        self.models[model_id].quota.record(self.now(), tokens)
        self._notify_change()

    def disable_provider(self, reason: str) -> None:
        for model_id, runtime in self.models.items():
            if runtime.state != ProviderState.DISABLED:
                self.transition(model_id, ProviderState.DISABLED, reason)

    def refresh(self) -> None:
        now = self.now()
        changed = False
        for runtime in self.models.values():
            if runtime.state == ProviderState.COOLDOWN and runtime.cooldown_until and now >= runtime.cooldown_until:
                runtime.state = ProviderState.READY
                runtime.state_reason = None
                runtime.cooldown_until = None
                changed = True
            if runtime.state == ProviderState.EXHAUSTED_TODAY:
                old_key = runtime.quota.day_key
                runtime.quota._purge(now)
                if old_key is not None and runtime.quota.day_key != old_key:
                    runtime.state = ProviderState.READY
                    runtime.state_reason = None
                    changed = True
        if changed:
            self._notify_change()

    def state_snapshot(self) -> list[dict[str, object]]:
        self.refresh()
        return [
            {
                "modelId": model_id,
                "state": runtime.state.value if runtime.config.enabled else ProviderState.DISABLED.value,
                "reason": runtime.state_reason if runtime.config.enabled else runtime.config.disabledReason,
                "cooldownUntil": runtime.cooldown_until.isoformat() if runtime.cooldown_until else None,
            }
            for model_id, runtime in sorted(self.models.items())
        ]

    def ordered_candidates(self, role: ModelRole, job_id: str, estimated_tokens: int) -> list[ModelRuntime]:
        self.refresh()
        now = self.now()
        candidates: list[ModelRuntime] = []
        for runtime in self.models.values():
            if role not in runtime.config.roles or not runtime.config.enabled or runtime.state != ProviderState.READY:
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
    def _is_retryable_5xx(error: BaseException) -> bool:
        # A 503 is usually overloaded and a 504 has already spent its timeout.
        # Retrying either on the same endpoint exhausted the small strong-model
        # daily quotas during the first pilot. Other 5xx may retry twice.
        return (
            isinstance(error, ProviderError)
            and error.status_code is not None
            and 500 <= error.status_code < 600
            and error.status_code not in {503, 504}
        )

    def _attempt(
        self,
        *,
        request: GenerationRequest,
        role: ModelRole,
        runtime: ModelRuntime,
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
        # An unfinished stage may be retried after a CLI restart. A route-local
        # sequence would then restart at 1 and silently dedupe the real call in
        # the append-only ledger. Attempt identity must be per physical call.
        attempt_id = uuid.uuid4().hex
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
            occurredAt=datetime.now(timezone.utc).isoformat(),
        )

    async def health_check(self) -> list[HealthResult]:
        provider = self.providers[self.registry.config.provider]
        results: list[HealthResult] = []
        self.registry.refresh()
        for model_id, runtime in self.registry.models.items():
            # A metadata GET cannot prove daily generation quota has reset.
            # Preserve restored cooldown/exhaustion/404 states across restarts.
            if not runtime.config.enabled or runtime.state != ProviderState.READY:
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
                if role in runtime.config.roles
                and runtime.config.enabled
                and runtime.state == ProviderState.COOLDOWN
            ]
            if cooldowns:
                if all(
                    runtime.state_reason in {
                        "provider 503/504 fast fallback",
                        "provider 5xx retries exhausted",
                        "provider transport failure",
                    }
                    for runtime in cooldowns
                ):
                    raise RoutingUnavailable(
                        f"all candidates failed temporarily for role {role.value}", attempts
                    )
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
                    retry=retry_if_exception(self._is_retryable_5xx),
                    stop=stop_after_attempt(3),
                    wait=wait_exponential(multiplier=0.25, min=0.25, max=2),
                    sleep=self._sleep,
                    reraise=True,
                )
                async for retry_attempt in retryer:
                    with retry_attempt:
                        if retry_attempt.retry_state.attempt_number > 1:
                            quota_reason = runtime.quota.block_reason(self.registry.now(), estimated_tokens)
                            if quota_reason is not None:
                                state = (
                                    ProviderState.EXHAUSTED_TODAY
                                    if quota_reason == "rpd"
                                    else ProviderState.COOLDOWN
                                )
                                self.registry.transition(
                                    runtime.config.id,
                                    state,
                                    f"local 90% {quota_reason.upper()} reserve reached before retry",
                                )
                                if attempts:
                                    attempts[-1] = AttemptRecord(
                                        **{
                                            **attempts[-1].as_dict(),
                                            "stateAfter": state.value,
                                            "fallbackReason": "retry_deferred_for_local_quota",
                                        }
                                    )
                                raise RoutingDeferred(
                                    "retry would exceed local quota reserve",
                                    retry_after_seconds=60.0,
                                    attempts=attempts,
                                )
                        state_before = runtime.state
                        started = time.perf_counter()
                        try:
                            response = await provider.generate(runtime.config.id, request)
                        except ProviderError as error:
                            last_error = error
                            self.registry.record_usage(runtime.config.id, estimated_tokens)
                            retry_reason = (
                                "http_5xx"
                                if self._is_retryable_5xx(error)
                                and retry_attempt.retry_state.attempt_number < 3
                                else None
                            )
                            attempts.append(
                                self._attempt(
                                    request=request,
                                    role=role,
                                    runtime=runtime,
                                    started=started,
                                    state_before=state_before,
                                    error=error,
                                    retry_reason=retry_reason,
                                )
                            )
                            raise
                        used_tokens = response.total_tokens or estimated_tokens
                        self.registry.record_usage(runtime.config.id, used_tokens)
                        attempts.append(
                            self._attempt(
                                request=request,
                                role=role,
                                runtime=runtime,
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
                if self.wait_for_cooldown and last_error.quota_scope == QuotaScope.MINUTE:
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
                fast_fallback = status in {503, 504}
                self.registry.transition(
                    runtime.config.id,
                    ProviderState.COOLDOWN,
                    "provider 503/504 fast fallback" if fast_fallback else "provider 5xx retries exhausted",
                    retry_after_seconds=self.registry.config.failureCooldownSeconds,
                )
                reason = "5xx_fast_fallback" if fast_fallback else "5xx_retries_exhausted"
            elif status is None:
                self.registry.transition(
                    runtime.config.id,
                    ProviderState.COOLDOWN,
                    "provider transport failure",
                    retry_after_seconds=self.registry.config.failureCooldownSeconds,
                )
                reason = "transport_error"
            else:
                # A request-specific 4xx (for example an unsupported schema or
                # an over-long prompt) does not prove that the endpoint itself
                # is unhealthy. Preserve READY and fail this job instead of
                # poisoning the shared provider state across future runs.
                reason = "request_rejected"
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
            if status is not None and 400 <= status < 500 and status not in {404, 429}:
                raise RoutingUnavailable(
                    f"provider rejected request with HTTP {status}", attempts
                )

        raise RoutingUnavailable(f"all candidates failed for role {role.value}", attempts)
