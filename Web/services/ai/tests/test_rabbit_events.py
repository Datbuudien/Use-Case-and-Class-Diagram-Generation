"""The real publisher against a throwaway RabbitMQ: envelope, routing key, persistence, and no failure when the broker
is not there. Needs a Docker daemon; skipped with the reason otherwise."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator

import aio_pika
import pytest

from app.usage.events import EXCHANGE, RabbitEvents

pytestmark = pytest.mark.rabbitmq

IMAGE = "rabbitmq:3.13.7-management-alpine"  # the image of infra/docker-compose.yml


@pytest.fixture(scope="module")
def rabbit_url() -> Iterator[str]:
    try:
        from testcontainers.core.container import DockerContainer
        from testcontainers.core.waiting_utils import wait_for_logs

        container = DockerContainer(IMAGE).with_exposed_ports(5672)
        container.start()
    except Exception as error:
        pytest.skip(f"RabbitMQ container unavailable: {type(error).__name__}: {error}")
    try:
        wait_for_logs(container, "Server startup complete", timeout=120)
        yield f"amqp://guest:guest@{container.get_container_host_ip()}:{container.get_exposed_port(5672)}/"
    finally:
        container.stop()


async def test_events_reach_a_bound_queue_as_persistent_envelopes(rabbit_url: str):
    events = RabbitEvents(rabbit_url, retry_s=0.5)
    await events.start()
    connection = await aio_pika.connect_robust(rabbit_url)
    try:
        channel = await connection.channel()
        exchange = await channel.declare_exchange(EXCHANGE, aio_pika.ExchangeType.TOPIC, durable=True)
        queue = await channel.declare_queue("", exclusive=True)
        await queue.bind(exchange, "usage.#")
        await queue.bind(exchange, "ai.job.#")
        for _ in range(100):
            if events._exchange is not None:
                break
            await asyncio.sleep(0.1)

        await events.publish("usage.recorded", {"jobId": "j1", "tokensIn": 10})
        await events.publish("ai.job.succeeded", {"jobId": "j1"})

        received = []
        for _ in range(2):
            message = await queue.get(timeout=5, fail=True)
            await message.ack()
            received.append(message)
    finally:
        await connection.close()
        await events.close()

    assert [m.routing_key for m in received] == ["usage.recorded", "ai.job.succeeded"]
    body = json.loads(received[0].body)
    assert set(body) == {"eventId", "type", "version", "occurredAt", "payload"}
    assert body["type"] == "usage.recorded"
    assert body["version"] == 1
    assert body["occurredAt"].endswith("Z")
    assert body["payload"] == {"jobId": "j1", "tokensIn": 10}
    assert received[0].message_id == body["eventId"]
    assert received[0].delivery_mode == aio_pika.DeliveryMode.PERSISTENT
    assert received[0].content_type == "application/json"


async def test_publishing_without_a_broker_does_not_raise():
    events = RabbitEvents("amqp://guest:guest@127.0.0.1:1/", retry_s=60)
    await events.start()
    await events.publish("usage.recorded", {"jobId": "j1"})
    await events.close()
