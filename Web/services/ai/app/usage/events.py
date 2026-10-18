"""Events on RabbitMQ (topic exchange `uml.events`): `usage.recorded` for every model call, `ai.job.*` for every job
status change. Envelope: `{eventId, type, version: 1, occurredAt, payload}`; consumers deduplicate by `eventId`.

Publishing never fails a job. When RabbitMQ is unreachable the event is dropped with a warning and the connection is
retried in the background; every model call is also a row in `ai.job_steps`, which is what a backfill would read.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import uuid4

import aio_pika
from aio_pika.abc import AbstractExchange, AbstractRobustConnection

log = logging.getLogger(__name__)

EXCHANGE = "uml.events"


def envelope(event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "eventId": str(uuid4()),
        "type": event_type,
        "version": 1,
        "occurredAt": datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "payload": payload,
    }


class Events(Protocol):
    async def publish(self, event_type: str, payload: dict[str, Any]) -> None: ...


class NoEvents:
    """No broker configured (unit tests, a run without RabbitMQ)."""

    async def publish(self, event_type: str, payload: dict[str, Any]) -> None:
        return None


class RabbitEvents:
    def __init__(self, url: str, *, publish_timeout_s: float = 5.0, retry_s: float = 5.0) -> None:
        self._url = url
        self._publish_timeout_s = publish_timeout_s
        self._retry_s = retry_s
        self._connection: AbstractRobustConnection | None = None
        self._exchange: AbstractExchange | None = None
        self._connector: asyncio.Task[None] | None = None

    async def start(self) -> None:
        """Connect in the background: the service starts, and answers, without RabbitMQ."""

        self._connector = asyncio.create_task(self._connect(), name="rabbitmq-connect")

    async def _connect(self) -> None:
        while True:
            try:
                self._connection = await aio_pika.connect_robust(self._url, timeout=10)
                channel = await self._connection.channel(publisher_confirms=True)
                self._exchange = await channel.declare_exchange(EXCHANGE, aio_pika.ExchangeType.TOPIC, durable=True)
                log.info("Publishing events to RabbitMQ exchange %s", EXCHANGE)
                return
            except asyncio.CancelledError:
                raise
            except Exception as error:
                log.warning("RabbitMQ not reachable (%s); retrying in %.0f s", type(error).__name__, self._retry_s)
                await asyncio.sleep(self._retry_s)

    async def publish(self, event_type: str, payload: dict[str, Any]) -> None:
        if self._exchange is None:
            log.warning("Event %s dropped: not connected to RabbitMQ", event_type)
            return
        body = envelope(event_type, payload)
        message = aio_pika.Message(
            json.dumps(body).encode("utf-8"),
            content_type="application/json",
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            message_id=body["eventId"],
            type=event_type,
        )
        try:
            async with asyncio.timeout(self._publish_timeout_s):
                await self._exchange.publish(message, routing_key=event_type)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            log.warning("Event %s not published: %s", event_type, type(error).__name__)

    async def close(self) -> None:
        if self._connector is not None:
            self._connector.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._connector
        if self._connection is not None:
            await self._connection.close()
