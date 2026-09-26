from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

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


def test_unknown_429_stops_live_wait_instead_of_retrying_forever() -> None:
    provider = ScriptedProvider({"only": [ProviderError("quota unknown", status_code=429)]})
    registry = ModelRegistry(_config([_model("only", 10)]))
    router = ModelRouter(registry, {"test": provider}, sleep=_no_sleep, wait_for_cooldown=True)
    with pytest.raises(RoutingDeferred):
        asyncio.run(router.route(ModelRole.STRUCTURED_IR, _request()))
    assert provider.calls["only"] == 1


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


def test_live_mode_does_not_wait_for_all_infrastructure_failures() -> None:
    registry = ModelRegistry(_config([_model("only", 10)]))
    registry.transition("only", ProviderState.COOLDOWN, "provider 503/504 fast fallback", retry_after_seconds=300)

    async def forbidden_sleep(_: float) -> None:
        raise AssertionError("infrastructure fallback must not sleep")

    router = ModelRouter(registry, {"test": ScriptedProvider({})}, sleep=forbidden_sleep, wait_for_cooldown=True)
    with pytest.raises(RoutingUnavailable, match="failed temporarily"):
        asyncio.run(router.route(ModelRole.REPAIR, _request()))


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


def test_request_specific_400_fails_job_without_disabling_or_fallback() -> None:
    router, provider = _router(
        [_model("first", 10), _model("second", 20)],
        {"first": [ProviderError("bad schema", status_code=400)], "second": [_response("second")]},
    )
    with pytest.raises(RoutingUnavailable, match="rejected request") as caught:
        asyncio.run(router.route(ModelRole.STRUCTURED_IR, _request()))
    assert provider.calls["second"] == 0
    assert router.registry.models["first"].state == ProviderState.READY
    assert caught.value.attempts[-1].fallbackReason == "request_rejected"
    assert caught.value.attempts[-1].occurredAt is not None


def test_retryable_500_retries_twice_then_succeeds_or_falls_back() -> None:
    errors = [ProviderError("temporary", status_code=500), ProviderError("temporary", status_code=500)]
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


@pytest.mark.parametrize("status", [503, 504])
def test_overload_or_timeout_5xx_falls_back_without_same_model_retry(status: int) -> None:
    router, provider = _router(
        [_model("first", 10), _model("second", 20)],
        {
            "first": [ProviderError("unavailable", status_code=status), _response("first")],
            "second": [_response("second")],
        },
    )
    result = asyncio.run(router.route(ModelRole.REPAIR, _request()))
    assert result.model_id == "second"
    assert provider.calls == {"first": 1, "second": 1}
    assert result.attempts[0].fallbackReason == "5xx_fast_fallback"
    assert result.attempts[0].retryReason is None


def test_retry_stops_at_local_quota_reserve() -> None:
    router, provider = _router(
        [_model("only", 10, rpm=2)],
        {"only": [ProviderError("temporary", status_code=500), _response("only")]},
    )
    with pytest.raises(RoutingDeferred) as caught:
        asyncio.run(router.route(ModelRole.REPAIR, _request(), estimated_tokens=1))
    assert provider.calls["only"] == 1
    assert caught.value.attempts[-1].fallbackReason == "retry_deferred_for_local_quota"
    assert router.registry.models["only"].state == ProviderState.COOLDOWN


def test_retry_after_restart_gets_new_attempt_identity() -> None:
    first, _ = _router([_model("only", 10)], {"only": [_response("only")]})
    second, _ = _router([_model("only", 10)], {"only": [_response("only")]})
    result1 = asyncio.run(first.route(ModelRole.STRUCTURED_IR, _request()))
    result2 = asyncio.run(second.route(ModelRole.STRUCTURED_IR, _request()))
    assert result1.attempts[0].attemptId != result2.attempts[0].attemptId


def test_quota_and_cooldown_survive_restart_and_expire() -> None:
    now = [datetime(2026, 9, 22, 12, 0, tzinfo=timezone.utc)]
    config = _config([_model("only", 10, rpm=2)])
    first = ModelRegistry(config, now=lambda: now[0])
    first.record_usage("only", 15)
    first.transition("only", ProviderState.COOLDOWN, "provider 503", retry_after_seconds=120)
    snapshot = first.export_state()
    second = ModelRegistry(config, now=lambda: now[0])
    second.restore_state(snapshot)
    assert second.models["only"].state == ProviderState.COOLDOWN
    assert second.models["only"].quota.day_requests == 1
    now[0] += timedelta(seconds=121)
    second.refresh()
    assert second.models["only"].state == ProviderState.READY
    assert second.models["only"].quota.day_requests == 1
    assert second.ordered_candidates(ModelRole.REPAIR, "next", 1)


def test_restored_daily_exhaustion_survives_health_but_resets_next_day() -> None:
    now = [datetime(2026, 9, 22, 12, 0, tzinfo=timezone.utc)]
    config = _config([_model("only", 10)])
    first = ModelRegistry(config, now=lambda: now[0])
    first.record_usage("only", 15)
    first.transition("only", ProviderState.EXHAUSTED_TODAY, "provider RPD exhausted")
    second = ModelRegistry(config, now=lambda: now[0])
    second.restore_state(first.export_state())
    provider = ScriptedProvider({})
    router = ModelRouter(second, {"test": provider})
    assert asyncio.run(router.health_check()) == []
    assert second.models["only"].state == ProviderState.EXHAUSTED_TODAY
    now[0] += timedelta(days=1)
    second.refresh()
    assert second.models["only"].state == ProviderState.READY


def test_restored_provider_404_stays_disabled_even_when_config_enabled() -> None:
    config = _config([_model("only", 10)])
    first = ModelRegistry(config)
    first.transition("only", ProviderState.DISABLED, "provider HTTP 404")
    second = ModelRegistry(config)
    second.restore_state(first.export_state())
    router = ModelRouter(second, {"test": ScriptedProvider({})})
    assert asyncio.run(router.health_check()) == []
    assert second.models["only"].state == ProviderState.DISABLED
    with pytest.raises(RoutingUnavailable):
        asyncio.run(router.route(ModelRole.REPAIR, _request()))


def test_quota_checkpoint_callback_and_configuration_mismatch() -> None:
    config = _config([_model("only", 10)])
    registry = ModelRegistry(config)
    snapshots: list[dict[str, object]] = []
    registry.set_on_change(snapshots.append)
    registry.record_usage("only", 15)
    registry.transition("only", ProviderState.COOLDOWN, "provider 503")
    assert len(snapshots) == 2
    assert snapshots[-1]["models"]["only"]["state"] == "COOLDOWN"
    different = _config([_model("only", 10, rpm=10)])
    with pytest.raises(ValueError, match="quota pool differs"):
        ModelRegistry(different).restore_state(snapshots[-1])


def test_pilot_role_mask_does_not_poison_shared_quota_checkpoint() -> None:
    first_config = _config([_model("first", 10), {**_model("second", 10), "enabled": False, "disabledReason": "pilot fixed to first"}])
    second_config = _config([{**_model("first", 10), "enabled": False, "disabledReason": "pilot fixed to second"}, _model("second", 10)])
    first = ModelRegistry(first_config)
    first.record_usage("first", 15)
    second = ModelRegistry(second_config)
    second.restore_state(first.export_state())
    assert second.models["second"].state == ProviderState.READY
    assert second.models["first"].quota.day_requests == 1
    assert [item.config.id for item in second.ordered_candidates(ModelRole.STRUCTURED_IR, "job", 1)] == ["second"]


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
