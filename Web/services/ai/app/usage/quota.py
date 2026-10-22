"""Daily token quota per user, kept in Redis: this service writes it, the gateway reads the same key.

`quota:tokens:{userId}:{yyyyMMdd}` counts tokens in + out of every model call that was not answered from LiteLLM's
cache; the day is the Vietnamese calendar day, so the quota resets at midnight where the users are. A per-user limit
in `quota:limit:{userId}` overrides the default. Both sides must agree on all of this — the gateway's
AiQuotaGatewayFilterFactory is tested against the same key vector as tests/test_usage.py.

A value that is not a number counts as absent — no tokens used, no override — as in the gateway and the stats service.

Redis down: the check lets the job through and logs an error (agreed: availability of the AI flow comes first); a
missed increment is logged too. Two jobs of one user running at once may overshoot the limit by one call each.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from uuid import UUID

from redis.asyncio import Redis
from redis.exceptions import RedisError

log = logging.getLogger(__name__)

# Asia/Ho_Chi_Minh, which has kept UTC+7 without daylight saving since 1975: a fixed offset gives the same day as the
# gateway's ZoneId.of("Asia/Ho_Chi_Minh") and needs no time zone database (absent on Windows and in slim images).
ZONE = timezone(timedelta(hours=7), "Asia/Ho_Chi_Minh")
TTL_SECONDS = 48 * 3600


def utcnow() -> datetime:
    return datetime.now(UTC)


def quota_key(user_id: UUID | str, now: datetime | None = None) -> str:
    day = (now or datetime.now(UTC)).astimezone(ZONE).strftime("%Y%m%d")
    return f"quota:tokens:{user_id}:{day}"


def limit_key(user_id: UUID | str) -> str:
    return f"quota:limit:{user_id}"


def resets_at(now: datetime | None = None) -> datetime:
    local = (now or datetime.now(UTC)).astimezone(ZONE)
    return datetime.combine(local.date() + timedelta(days=1), datetime.min.time(), tzinfo=ZONE)


@dataclass(frozen=True)
class QuotaStatus:
    used: int
    limit: int
    resets_at: datetime
    checked_at: datetime

    @property
    def exhausted(self) -> bool:
        return self.used >= self.limit

    @property
    def retry_after_s(self) -> int:
        return max(1, int((self.resets_at - self.checked_at).total_seconds()))


class QuotaExceeded(Exception):
    def __init__(self, status: QuotaStatus) -> None:
        super().__init__(f"daily token quota used: {status.used}/{status.limit}")
        self.status = status


class Quota:
    def __init__(self, redis: Redis, *, default_limit: int, clock: Callable[[], datetime] | None = None) -> None:
        self._redis = redis
        self._default_limit = default_limit
        self._clock = clock or utcnow

    async def status(self, user_id: UUID) -> QuotaStatus | None:
        """None when Redis cannot be read."""

        now = self._clock()
        try:
            used, limit = await self._redis.mget(quota_key(user_id, now), limit_key(user_id))
        except RedisError as error:
            log.error("Quota cannot be read, letting the request through: %s", type(error).__name__)
            return None
        return QuotaStatus(
            used=_number(used, 0),
            limit=_number(limit, self._default_limit),
            resets_at=resets_at(now),
            checked_at=now,
        )

    async def ensure(self, user_id: UUID) -> None:
        status = await self.status(user_id)
        if status is not None and status.exhausted:
            raise QuotaExceeded(status)

    async def consume(self, user_id: UUID, tokens: int) -> None:
        if tokens <= 0:
            return
        key = quota_key(user_id, self._clock())
        try:
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.incrby(key, tokens)
                pipe.expire(key, TTL_SECONDS)
                await pipe.execute()
        except RedisError as error:
            log.error("Quota not charged %d tokens for %s: %s", tokens, user_id, type(error).__name__)


def _number(value: bytes | str | None, fallback: int) -> int:
    if value is None:
        return fallback
    try:
        return int(value)
    except ValueError:
        log.warning("Quota value %r is not a number, using %d", value, fallback)
        return fallback
