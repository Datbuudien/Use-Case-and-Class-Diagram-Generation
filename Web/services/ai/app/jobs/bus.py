"""In-memory progress events per job, with replay.

Every event a job emits is kept until a while after the job ends, so a client that opens the stream late (or
reconnects with Last-Event-ID) receives the whole sequence from where it stands, never a gap. One process owns a job
from start to finish, which is what makes memory enough; running several instances would need Redis pub/sub here.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from app.domain.job import Stage


@dataclass(frozen=True)
class JobEvent:
    seq: int
    stage: Stage
    data: dict[str, Any]


@dataclass
class _Channel:
    history: list[JobEvent] = field(default_factory=list)
    subscribers: set[asyncio.Queue[JobEvent]] = field(default_factory=set)
    closed: bool = False


class EventBus:
    def __init__(self, retention_s: float) -> None:
        self._retention_s = retention_s
        self._channels: dict[UUID, _Channel] = {}

    def open(self, job_id: UUID) -> None:
        self._channels.setdefault(job_id, _Channel())

    def knows(self, job_id: UUID) -> bool:
        return job_id in self._channels

    def publish(self, job_id: UUID, stage: Stage, **data: Any) -> JobEvent | None:
        """Record and fan out one event. Anything after the terminal event is dropped: a job ends once."""

        channel = self._channels.setdefault(job_id, _Channel())
        if channel.closed:
            return None
        event = JobEvent(
            seq=len(channel.history) + 1,
            stage=stage,
            data={"jobId": str(job_id), "stage": stage.value, "at": datetime.now(UTC).isoformat(), **data},
        )
        channel.history.append(event)
        for queue in channel.subscribers:
            queue.put_nowait(event)
        if stage.terminal:
            channel.closed = True
            asyncio.get_running_loop().call_later(self._retention_s, self._channels.pop, job_id, None)
        return event

    async def subscribe(self, job_id: UUID, after_seq: int = 0) -> AsyncIterator[JobEvent]:
        """Events with seq > after_seq, replayed then live, ending with the terminal event."""

        channel = self._channels.setdefault(job_id, _Channel())
        # Taking the backlog and registering the queue happen without an await in between, so no event can fall
        # between the two.
        backlog = [event for event in channel.history if event.seq > after_seq]
        if channel.closed:
            for event in backlog:
                yield event
            return
        queue: asyncio.Queue[JobEvent] = asyncio.Queue()
        channel.subscribers.add(queue)
        try:
            for event in backlog:
                yield event
                if event.stage.terminal:
                    return
            while True:
                event = await queue.get()
                if event.seq <= after_seq:
                    continue
                yield event
                if event.stage.terminal:
                    return
        finally:
            channel.subscribers.discard(queue)
