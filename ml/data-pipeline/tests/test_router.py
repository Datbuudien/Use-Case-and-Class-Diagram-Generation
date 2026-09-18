from __future__ import annotations

import asyncio

import pytest

from pipeline.config import RegistryConfig
from pipeline.provider import ScriptedProvider
from pipeline.router import ModelRegistry, ModelRouter
from pipeline.types import (
    GenerationRequest,
    ModelRole,
    ProviderError,
    ProviderResponse,
    ProviderState,
    QuotaScope,
    RoutingDeferred,
    RoutingUnavailable,
)


async def _no_sleep(_: float) -> None:
    return None


def _response(model: str = "model") -> ProviderResponse:
    return ProviderResponse("{}", model, 10, 5, 15, "STOP")


def _request(job: str = "job-a") -> GenerationRequest:
    return GenerationRequest(job, None, "usecase", [{"role": "user", "content": "prompt"}])


def _config(models: list[dict]) -> RegistryConfig:
    return RegistryConfig.model_validate(
        {
            "version": 1,
            "provider": "test",
            "requestTimeoutSeconds": 45,
            "failureCooldownSeconds": 300,
            "reserveRatio": 0.9,
            "resetTimezone": "America/Los_Angeles",
            "models": models,
        }
    )


def _model(model_id: str, priority: int, *, weight: int = 100, rpm: int = 100) -> dict:
    return {
        "id": model_id,
        "roles": ["requirements", "structured_ir", "repair"],
        "capabilities": ["text", "structured_output"],
        "priority": priority,
        "weight": weight,
        "quota": {"rpm": rpm, "tpm": 1000000, "rpd": 1000},
    }


def _router(models: list[dict], scripts: dict[str, list[ProviderResponse | Exception]]) -> tuple[ModelRouter, ScriptedProvider]:
    provider = ScriptedProvider(scripts)
    registry = ModelRegistry(_config(models))
    return ModelRouter(registry, {"test": provider}, sleep=_no_sleep), provider


def test_weighted_primary_selection_is_deterministic_and_near_70_30() -> None:
    registry = ModelRegistry(_config([_model("primary", 10, weight=70), _model("secondary", 10, weight=30)]))
    selected = [registry.ordered_candidates(ModelRole.STRUCTURED_IR, f"job-{index}", 1)[0].config.id for index in range(1000)]
    assert selected == [registry.ordered_candidates(ModelRole.STRUCTURED_IR, f"job-{index}", 1)[0].config.id for index in range(1000)]
    assert 650 <= selected.count("primary") <= 750


def test_minute_429_cools_down_and_defers_without_fallback() -> None:
    error = ProviderError("minute quota", status_code=429, retry_after_seconds=7, quota_scope=QuotaScope.MINUTE)
    router, provider = _router(
        [_model("first", 10), _model("second", 20)],
        {"first": [error], "second": [_response("second")]},
    )
    with pytest.raises(RoutingDeferred) as caught:
        asyncio.run(router.route(ModelRole.STRUCTURED_IR, _request()))
    assert caught.value.retry_after_seconds == 7
    assert provider.calls["second"] == 0
    assert router.registry.models["first"].state == ProviderState.COOLDOWN
    assert caught.value.attempts[-1].fallbackReason == "deferred_for_minute_quota"


def test_live_wait_mode_retries_same_model_after_minute_cooldown() -> None:
    error = ProviderError("minute quota", status_code=429, retry_after_seconds=0.01, quota_scope=QuotaScope.MINUTE)
    provider = ScriptedProvider({"only": [error, _response("only")]})
    registry = ModelRegistry(_config([_model("only", 10)]))
    router = ModelRouter(registry, {"test": provider}, wait_for_cooldown=True)
    result = asyncio.run(router.route(ModelRole.STRUCTURED_IR, _request()))
    assert result.model_id == "only"
    assert provider.calls["only"] == 2
    assert len(result.attempts) == 2
    assert result.attempts[0].fallbackReason == "deferred_for_minute_quota"
    assert result.attempts[0].attemptId != result.attempts[1].attemptId


def test_daily_429_falls_back_and_marks_model_exhausted() -> None:
    error = ProviderError("daily quota", status_code=429, quota_scope=QuotaScope.DAY)
    router, provider = _router(
        [_model("first", 10), _model("second", 20)],
        {"first": [error], "second": [_response("second")]},
    )
    result = asyncio.run(router.route(ModelRole.STRUCTURED_IR, _request()))
    assert result.model_id == "second"
    assert provider.calls == {"first": 1, "second": 1}
    assert router.registry.models["first"].state == ProviderState.EXHAUSTED_TODAY
    assert result.attempts[0].fallbackReason == "daily_quota_exhausted"


def test_404_disables_model_then_falls_back() -> None:
    router, _ = _router(
        [_model("missing", 10), _model("second", 20)],
        {"missing": [ProviderError("missing", status_code=404)], "second": [_response("second")]},
    )
    result = asyncio.run(router.route(ModelRole.REPAIR, _request()))
    assert result.model_id == "second"
    assert router.registry.models["missing"].state == ProviderState.DISABLED
    assert result.attempts[0].fallbackReason == "model_unavailable"


def test_5xx_retries_twice_then_succeeds_or_falls_back() -> None:
    errors = [ProviderError("temporary", status_code=503), ProviderError("temporary", status_code=503)]
    router, provider = _router([_model("first", 10)], {"first": [*errors, _response("first")]})
    result = asyncio.run(router.route(ModelRole.STRUCTURED_IR, _request()))
    assert result.model_id == "first"
    assert provider.calls["first"] == 3
    assert len(result.attempts) == 3

    router2, provider2 = _router(
        [_model("first", 10), _model("second", 20)],
        {
            "first": [ProviderError("temporary", status_code=500) for _ in range(3)],
            "second": [_response("second")],
        },
    )
    result2 = asyncio.run(router2.route(ModelRole.STRUCTURED_IR, _request("job-b")))
    assert result2.model_id == "second"
    assert provider2.calls["first"] == 3
    assert result2.attempts[2].fallbackReason == "5xx_retries_exhausted"
    assert router2.registry.models["first"].state == ProviderState.COOLDOWN


def test_401_stops_entire_provider() -> None:
    router, provider = _router(
        [_model("first", 10), _model("second", 20)],
        {"first": [ProviderError("unauthorized", status_code=401)], "second": [_response("second")]},
    )
    with pytest.raises(RoutingUnavailable):
        asyncio.run(router.route(ModelRole.STRUCTURED_IR, _request()))
    assert provider.calls["second"] == 0
    assert all(runtime.state == ProviderState.DISABLED for runtime in router.registry.models.values())


def test_local_90_percent_rpm_reserve_defers_tenth_call() -> None:
    router, provider = _router([_model("only", 10, rpm=10)], {"only": [_response("only") for _ in range(9)]})
    for index in range(9):
        asyncio.run(router.route(ModelRole.STRUCTURED_IR, _request(f"job-{index}"), estimated_tokens=1))
    with pytest.raises(RoutingDeferred):
        asyncio.run(router.route(ModelRole.STRUCTURED_IR, _request("job-9"), estimated_tokens=1))
    assert provider.calls["only"] == 9
