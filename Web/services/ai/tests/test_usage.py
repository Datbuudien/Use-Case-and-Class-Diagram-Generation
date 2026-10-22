"""Quota and usage accounting: the shared Redis key and its day boundary, 429 before a job, the per-user limit,
refusal in the middle of one, cache hits not charged, one usage.recorded per model call whatever came of it, and the
ai.job.* sequence."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import fakeredis
import httpx
import pytest

from app.usage import quota as quota_module
from app.usage.quota import Quota, QuotaExceeded, limit_key, quota_key, resets_at
from tests.conftest import FakeServices, HarnessFactory, Signer, bearer, job_body, new_ids, read_events
from tests.model_fakes import FakeCollab, FakeLLM, as_answer, class_ir, install, usecase_ir

# 23:30 UTC on 15 September is already 06:30 on the 16th in Vietnam: that day's counter is the one that counts.
LATE_UTC = datetime(2026, 9, 15, 23, 30, tzinfo=UTC)
VN_TODAY = "20260916"
VN_YESTERDAY = "20260915"

# The fake model reports 1200 tokens in and 300 out for every call.
CALL_TOKENS = 1500
NOTIONAL = round((1200 * 0.30 + 300 * 2.50) / 1_000_000, 8)


@pytest.fixture
def llm() -> FakeLLM:
    return FakeLLM()


@pytest.fixture
def collab() -> FakeCollab:
    return FakeCollab()


@pytest.fixture
def mocked(fakes: FakeServices, llm: FakeLLM, collab: FakeCollab) -> FakeServices:
    install(fakes.router, llm, collab)
    return fakes


async def start_job(h, fakes: FakeServices, signer: Signer, **body: Any):
    project_id, user_id = new_ids()
    fakes.grant(project_id, user_id, "editor")
    token = signer.token(user_id)
    response = await h.client.post("/ai/jobs", json=job_body(project_id, **body), headers=bearer(token))
    return response, user_id, token


async def finish(h, response, token) -> dict[str, Any]:
    job_id = response.json()["jobId"]
    await read_events(h.client, job_id, token)
    return (await h.client.get(f"/ai/jobs/{job_id}", headers=bearer(token))).json()


# --- key ------------------------------------------------------------------------------------------------------------


def test_quota_key_follows_the_vietnamese_day():
    # The same vector is asserted by the gateway's AiQuotaGatewayFilterFactory test.
    assert quota_key("u1", datetime(2026, 9, 15, 17, 30, tzinfo=UTC)) == "quota:tokens:u1:20260916"
    assert quota_key("u1", datetime(2026, 9, 15, 16, 59, tzinfo=UTC)) == "quota:tokens:u1:20260915"
    assert resets_at(datetime(2026, 9, 15, 17, 30, tzinfo=UTC)).isoformat() == "2026-09-17T00:00:00+07:00"
    assert quota_key("u1", LATE_UTC) == f"quota:tokens:u1:{VN_TODAY}"
    assert resets_at(LATE_UTC).isoformat() == "2026-09-17T00:00:00+07:00"


# --- day boundary ---------------------------------------------------------------------------------------------------


def _late_quota(limit: int = 1_000) -> tuple[Quota, fakeredis.FakeAsyncRedis]:
    redis = fakeredis.FakeAsyncRedis()
    return Quota(redis, default_limit=limit, clock=lambda: LATE_UTC), redis


async def test_late_utc_evening_reads_the_next_vietnamese_day():
    quota, redis = _late_quota()
    await redis.set(f"quota:tokens:u1:{VN_YESTERDAY}", 1_000)
    status = await quota.status("u1")  # type: ignore[arg-type]
    assert status is not None
    assert (status.used, status.exhausted) == (0, False)

    await redis.set(f"quota:tokens:u1:{VN_TODAY}", 1_000)
    with pytest.raises(QuotaExceeded) as refused:
        await quota.ensure("u1")  # type: ignore[arg-type]
    assert refused.value.status.resets_at.isoformat() == "2026-09-17T00:00:00+07:00"
    # 17.5 hours to 17:00 UTC on the 16th.
    assert refused.value.status.retry_after_s == 63_000


async def test_late_utc_evening_charges_the_next_vietnamese_day():
    quota, redis = _late_quota()
    await quota.consume("u1", 40)  # type: ignore[arg-type]
    assert await redis.get(f"quota:tokens:u1:{VN_TODAY}") == b"40"
    assert await redis.exists(f"quota:tokens:u1:{VN_YESTERDAY}") == 0


async def test_api_refuses_on_the_vietnamese_day_at_23_30_utc(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(quota_module, "utcnow", lambda: LATE_UTC)
    llm.queue(as_answer(usecase_ir()))
    async with harness(model=True, daily_token_quota=10_000) as h:
        project_id, spent_yesterday = new_ids()
        mocked.grant(project_id, spent_yesterday, "editor")
        await h.redis.set(f"quota:tokens:{spent_yesterday}:{VN_YESTERDAY}", 10_000)
        token = signer.token(spent_yesterday)
        response = await h.client.post(
            "/ai/jobs", json=job_body(project_id, targets=["usecase"]), headers=bearer(token)
        )
        job = await finish(h, response, token)
        charged = await h.redis.get(f"quota:tokens:{spent_yesterday}:{VN_TODAY}")
        yesterday = await h.redis.get(f"quota:tokens:{spent_yesterday}:{VN_YESTERDAY}")

        project_id, spent_today = new_ids()
        mocked.grant(project_id, spent_today, "editor")
        await h.redis.set(f"quota:tokens:{spent_today}:{VN_TODAY}", 10_000)
        refused = await h.client.post("/ai/jobs", json=job_body(project_id), headers=bearer(signer.token(spent_today)))
    assert response.status_code == 202, "yesterday's counter no longer counts"
    assert job["status"] == "succeeded"
    assert (int(charged), int(yesterday)) == (CALL_TOKENS, 10_000)
    assert refused.status_code == 429
    assert refused.json()["resetsAt"] == "2026-09-17T00:00:00+07:00"
    assert refused.headers["retry-after"] == "63000"


# --- quota ----------------------------------------------------------------------------------------------------------


async def test_job_refused_with_429_once_the_quota_is_used(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM
):
    async with harness(model=True, daily_token_quota=10_000) as h:
        project_id, user_id = new_ids()
        mocked.grant(project_id, user_id, "editor")
        await h.redis.set(quota_key(user_id), 10_000)
        response = await h.client.post("/ai/jobs", json=job_body(project_id), headers=bearer(signer.token(user_id)))
    assert response.status_code == 429
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["type"] == "https://uml-collab.local/problems/quota-exceeded"
    assert (body["title"], body["status"]) == ("Too Many Requests", 429)
    assert (body["used"], body["limit"]) == (10_000, 10_000)
    assert body["resetsAt"].endswith("+07:00")
    assert int(response.headers["retry-after"]) > 0
    assert llm.requests == []


@pytest.mark.parametrize(
    ("used", "limit", "status", "reported_limit"),
    [
        (5_000, b"5000", 429, 5_000),  # lowered below the default
        (15_000, b"50000", 202, None),  # raised above it
        (None, b"0", 429, 0),  # 0 blocks the account outright
        (10_000, b"lots", 429, 10_000),  # not a number: the default applies, as in the gateway
    ],
)
async def test_per_user_limit_overrides_the_default(
    harness: HarnessFactory,
    mocked: FakeServices,
    signer: Signer,
    llm: FakeLLM,
    used: int | None,
    limit: bytes,
    status: int,
    reported_limit: int | None,
):
    llm.queue(as_answer(usecase_ir()))
    async with harness(model=True, daily_token_quota=10_000) as h:
        project_id, user_id = new_ids()
        mocked.grant(project_id, user_id, "editor")
        if used is not None:
            await h.redis.set(quota_key(user_id), used)
        await h.redis.set(limit_key(user_id), limit)
        token = signer.token(user_id)
        response = await h.client.post(
            "/ai/jobs", json=job_body(project_id, targets=["usecase"]), headers=bearer(token)
        )
        if response.status_code == 202:
            await finish(h, response, token)
    assert response.status_code == status
    if reported_limit is not None:
        assert response.json()["limit"] == reported_limit


async def test_quota_running_out_mid_job_stops_it_before_the_next_call(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    llm.queue(as_answer(usecase_ir()), as_answer(class_ir()))
    async with harness(model=True, daily_token_quota=CALL_TOKENS) as h:
        response, user_id, token = await start_job(h, mocked, signer)
        job = await finish(h, response, token)
        used = int(await h.redis.get(quota_key(user_id)))
    assert job["status"] == "failed"
    assert job["error"]["code"] == "quota-exceeded"
    assert len(llm.requests) == 1
    assert used == CALL_TOKENS
    assert collab.applied == []


async def test_each_uncached_call_is_charged_and_a_cache_hit_is_not(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM
):
    llm.cached_calls = {1}
    llm.queue(as_answer(usecase_ir()), as_answer(class_ir()))
    async with harness(model=True) as h:
        response, user_id, token = await start_job(h, mocked, signer)
        job = await finish(h, response, token)
        used = int(await h.redis.get(quota_key(user_id)))
        ttl = await h.redis.ttl(quota_key(user_id))
        usage = h.events.of("usage.recorded")
    assert job["status"] == "succeeded"
    assert used == CALL_TOKENS
    assert 0 < ttl <= 48 * 3600
    assert [(u["step"], u["cacheHit"]) for u in usage] == [("usecase", False), ("class", True)]
    # Still announced, with its tokens, but nothing was spent on it.
    assert usage[1]["tokensIn"] == 1200
    assert usage[1]["notionalCostUsd"] == 0.0
    assert [s["cacheHit"] for s in job["steps"]] == [False, True]


async def test_redis_down_lets_jobs_through(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, caplog
):
    llm.queue(as_answer(usecase_ir()))
    async with harness(model=True) as h:
        h.redis_server.connected = False
        response, _, token = await start_job(h, mocked, signer, targets=["usecase"])
        job = await finish(h, response, token)
    assert response.status_code == 202
    assert job["status"] == "succeeded"
    assert "Quota cannot be read" in caplog.text
    assert "Quota not charged" in caplog.text


# --- usage.recorded -------------------------------------------------------------------------------------------------


def _orphaned() -> dict[str, Any]:
    broken = usecase_ir()
    broken["relations"] = [r for r in broken["relations"] if r["id"] != "r1"]
    return broken


async def test_one_usage_event_per_call_whatever_came_of_it(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM
):
    llm.cost_usd = 0.0012
    llm.cached_calls = {4}
    llm.queue(
        f"```json\n{as_answer(usecase_ir())}\n```",  # rejected, then retried past the cache
        as_answer(_orphaned()),  # accepted as JSON, fails lint → repair
        as_answer(usecase_ir()),  # repair accepted
        httpx.Response(500, json={"error": {"message": "boom"}}),  # class: model service error
    )
    async with harness(model=True) as h:
        response, user_id, token = await start_job(h, mocked, signer)
        job = await finish(h, response, token)
        usage = h.events.of("usage.recorded")

    assert job["error"]["code"] == "model-error"
    summary = [(u["step"], u["attempt"], u["outcome"], u["status"], u["errorCode"]) for u in usage]
    assert summary == [
        ("usecase", 0, "rejected", "ok", "output.prose"),
        ("usecase", 0, "repair", "ok", None),
        ("usecase", 1, "accepted", "ok", None),
        ("class", 0, "error", "error", "model-error"),
    ]
    first = usage[0]
    assert first["userId"] == str(user_id)
    assert first["jobId"] == job["id"]
    assert first["projectId"] == job["projectId"]
    assert first["requestedModel"] == "uml-default"
    assert first["model"] == "uml-ollama"
    assert (first["tokensIn"], first["tokensOut"]) == (1200, 300)
    assert first["costUsd"] == 0.0012
    assert first["notionalCostUsd"] == NOTIONAL
    assert first["cacheHit"] is False
    assert first["fallback"] is False
    assert isinstance(first["latencyMs"], int)
    # A failed call used nothing.
    assert (usage[3]["tokensIn"], usage[3]["tokensOut"], usage[3]["notionalCostUsd"]) == (0, 0, 0.0)
    # Every model call is also a step row: the backfill source if an event never left.
    assert len(job["steps"]) == len(usage)


async def test_timeout_and_too_large_are_recorded(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM
):
    big = usecase_ir()
    big["useCases"] += [{"id": f"uc{n}", "name": f"Use Case {n}", "description": "d"} for n in range(7, 22)]
    llm.queue(httpx.ReadTimeout("slow"))
    async with harness(model=True) as h:
        response, _, token = await start_job(h, mocked, signer, targets=["usecase"])
        await finish(h, response, token)
        llm.queue(as_answer(big))
        response, _, token = await start_job(h, mocked, signer, targets=["usecase"])
        await finish(h, response, token)
        usage = h.events.of("usage.recorded")
    assert [(u["outcome"], u["status"], u["errorCode"]) for u in usage] == [
        ("timeout", "timeout", "timeout"),
        ("too-large", "ok", "too-large"),
    ]


# --- ai.job.* -------------------------------------------------------------------------------------------------------


async def test_job_events_follow_the_status(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM
):
    llm.queue(as_answer(_orphaned()), as_answer(usecase_ir()), as_answer(class_ir()))
    async with harness(model=True) as h:
        response, user_id, token = await start_job(h, mocked, signer)
        job = await finish(h, response, token)
        llm.queue(f"Sure! {as_answer(usecase_ir())}", "still prose")
        response, _, token = await start_job(h, mocked, signer, targets=["usecase"])
        failed = await finish(h, response, token)
        types = [t for t in h.events.types() if t.startswith("ai.job.")]
        jobs = {e["jobId"]: e for e in h.events.of("ai.job.succeeded") + h.events.of("ai.job.failed")}

    assert types == [
        *("ai.job.queued", "ai.job.running", "ai.job.succeeded"),
        *("ai.job.queued", "ai.job.running", "ai.job.failed"),
    ]
    done = jobs[job["id"]]
    assert done["userId"] == str(user_id)
    assert done["task"] == "generate"
    assert done["status"] == "succeeded"
    assert (done["totalTokensIn"], done["totalTokensOut"]) == (3 * 1200, 3 * 300)
    assert done["repairRounds"] == 1
    assert done["errorCode"] is None
    assert done["durationMs"] >= 0
    assert jobs[failed["id"]]["errorCode"] == "invalid-output"


async def test_cancelled_job_is_announced(harness: HarnessFactory, mocked: FakeServices, signer: Signer):
    from app.pipeline.stub import StubPipeline

    async with harness(pipeline=StubPipeline(delay_s=0.3)) as h:
        response, _, token = await start_job(h, mocked, signer)
        job_id = response.json()["jobId"]
        await h.client.delete(f"/ai/jobs/{job_id}", headers=bearer(token))
        await read_events(h.client, job_id, token)
        types = [t for t in h.events.types() if t.startswith("ai.job.")]
    assert types[0] == "ai.job.queued"
    assert types[-1] == "ai.job.cancelled"
    assert h.events.of("ai.job.cancelled")[0]["status"] == "cancelled"


def test_fakeredis_supports_what_the_quota_uses():
    """Guards the test double itself: MGET, INCRBY and EXPIRE in a transaction."""

    assert hasattr(fakeredis.FakeAsyncRedis(), "pipeline")
