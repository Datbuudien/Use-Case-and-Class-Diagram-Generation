"""Shared fixtures: a signing key and its key set, fake auth/project services (respx), SQLite in place of Postgres,
and an app client that runs the real lifespan (workers included)."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import fakeredis
import httpx
import jwt
import pytest
import respx
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.db.models import SCHEMA, Base
from app.main import create_app
from app.pipeline.base import Pipeline
from app.pipeline.stub import StubPipeline
from app.settings import Settings

JWKS_URL = "http://auth.test/.well-known/jwks.json"
PROJECT_URL = "http://project.test"
LITELLM_URL = "http://litellm.test"
COLLAB_URL = "http://collab.test"
ISSUER = "uml-auth"
INTERNAL_TOKEN = "internal-test-token"
KID = "test-key"


@dataclass(frozen=True)
class Signer:
    private_key: rsa.RSAPrivateKey
    kid: str = KID

    def token(
        self, user_id: UUID, *, audience: str = "uml-api", issuer: str = ISSUER, ttl_s: int = 900, **extra: Any
    ) -> str:
        now = int(time.time())
        claims = {"sub": str(user_id), "iss": issuer, "aud": [audience], "iat": now, "exp": now + ttl_s, **extra}
        return jwt.encode(claims, self.private_key, algorithm="RS256", headers={"kid": self.kid})

    def jwk(self) -> dict[str, Any]:
        key = json.loads(RSAAlgorithm.to_jwk(self.private_key.public_key()))
        return {**key, "kid": self.kid, "use": "sig", "alg": "RS256"}


def new_signer(kid: str = KID) -> Signer:
    return Signer(rsa.generate_private_key(public_exponent=65537, key_size=2048), kid)


@pytest.fixture(scope="session")
def signer() -> Signer:
    return new_signer()


@dataclass
class FakeServices:
    """Answers of the auth key set and the project access endpoint, editable per test."""

    signer: Signer
    roles: dict[tuple[UUID, UUID], str] = field(default_factory=dict)
    project_status: int | None = None
    access_calls: list[httpx.Request] = field(default_factory=list)
    jwks_calls: int = 0
    extra_keys: list[dict[str, Any]] = field(default_factory=list)
    # The respx router, for tests that mock more services (LiteLLM, collaboration).
    router: Any = None

    def grant(self, project_id: UUID, user_id: UUID, role: str) -> None:
        self.roles[(project_id, user_id)] = role

    def _jwks(self, _: httpx.Request) -> httpx.Response:
        self.jwks_calls += 1
        return httpx.Response(200, json={"keys": [self.signer.jwk(), *self.extra_keys]})

    def _access(self, request: httpx.Request, project_id: str) -> httpx.Response:
        self.access_calls.append(request)
        if self.project_status is not None:
            return httpx.Response(self.project_status)
        if request.headers.get("X-Internal-Token") != INTERNAL_TOKEN:
            return httpx.Response(401)
        role = self.roles.get((UUID(project_id), UUID(request.url.params["userId"])))
        return httpx.Response(200, json={"role": role}) if role else httpx.Response(404)


@pytest.fixture
def fakes(signer: Signer) -> AsyncIterator[FakeServices]:
    services = FakeServices(signer)
    with respx.mock(assert_all_called=False) as router:
        router.get(JWKS_URL).mock(side_effect=services._jwks)
        router.get(url__regex=rf"^{PROJECT_URL}/internal/projects/(?P<project_id>[^/]+)/access").mock(
            side_effect=services._access
        )
        services.router = router
        yield services


def make_settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "database_url": f"sqlite+aiosqlite:///{(tmp_path / 'ai.db').as_posix()}",
        "run_migrations": False,
        "jwks_url": JWKS_URL,
        "jwt_issuer": ISSUER,
        "project_internal_url": PROJECT_URL,
        "litellm_base_url": LITELLM_URL,
        "litellm_api_key": "sk-test",
        "collab_internal_url": COLLAB_URL,
        "internal_token": INTERNAL_TOKEN,
        # Unit tests drive the stub unless they ask for the model pipeline (`harness(model=True)`).
        "pipeline": "stub",
        "sse_ping_s": 60,
        **overrides,
    }
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


async def sqlite_engine(settings: Settings) -> AsyncEngine:
    # SQLite has no schemas: the `ai` schema of every table is mapped away.
    engine = create_async_engine(settings.database_url).execution_options(schema_translate_map={SCHEMA: None})
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    return engine


@dataclass
class RecordingEvents:
    """Stands in for RabbitMQ: keeps every published event, in order."""

    published: list[tuple[str, dict[str, Any]]] = field(default_factory=list)

    async def publish(self, event_type: str, payload: dict[str, Any]) -> None:
        self.published.append((event_type, payload))

    def of(self, event_type: str) -> list[dict[str, Any]]:
        return [payload for kind, payload in self.published if kind == event_type]

    def types(self) -> list[str]:
        return [kind for kind, _ in self.published]


@dataclass
class Harness:
    client: httpx.AsyncClient
    settings: Settings
    engine: AsyncEngine
    redis: fakeredis.FakeAsyncRedis
    events: RecordingEvents
    # `redis_server.connected = False` makes every Redis call fail, as with Redis down.
    redis_server: fakeredis.FakeServer


HarnessFactory = Callable[..., Any]


@pytest.fixture
def harness(tmp_path: Path) -> HarnessFactory:
    """`async with harness(pipeline=..., **settings) as h:` — the app with its lifespan running. With `model=True`
    the app builds its real model pipeline against the mocked LiteLLM and collaboration services."""

    engines: list[AsyncEngine] = []
    # One Redis and one event log per test, shared by restarts of the app within it.
    redis_server = fakeredis.FakeServer()
    redis = fakeredis.FakeAsyncRedis(server=redis_server)
    events = RecordingEvents()

    @asynccontextmanager
    async def start(
        pipeline: Pipeline | None = None, *, model: bool = False, **overrides: Any
    ) -> AsyncIterator[Harness]:
        if model:
            overrides["pipeline"] = "model"
        settings = make_settings(tmp_path, **overrides)
        engine = engines[0] if engines else await sqlite_engine(settings)
        engines[:] = [engine]
        app = create_app(
            settings,
            engine=engine,
            pipeline=None if model else (pipeline or StubPipeline()),
            redis=redis,
            events=events,
        )
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://ai.test") as client:
                yield Harness(client, settings, engine, redis, events, redis_server)

    return start


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def job_body(project_id: UUID, **overrides: Any) -> dict[str, Any]:
    return {
        "projectId": str(project_id),
        "task": "generate",
        "prompt": "A library lends books to members; librarians manage the catalogue.",
        "language": "en",
        **overrides,
    }


@dataclass(frozen=True)
class SseEvent:
    id: str | None
    event: str
    data: dict[str, Any]


def parse_sse(text: str) -> list[SseEvent]:
    events: list[SseEvent] = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        fields: dict[str, str] = {}
        for line in block.split("\n"):
            if not line or line.startswith(":"):
                continue
            name, _, value = line.partition(":")
            fields[name] = value.removeprefix(" ")
        if "event" in fields:
            events.append(SseEvent(fields.get("id"), fields["event"], json.loads(fields.get("data", "{}"))))
    return events


async def read_events(client: httpx.AsyncClient, job_id: str, token: str, **headers: str) -> list[SseEvent]:
    response = await asyncio.wait_for(
        client.get(f"/ai/jobs/{job_id}/events", headers={**bearer(token), **headers}), timeout=10
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    return parse_sse(response.text)


async def wait_until(
    probe: Callable[[], Awaitable[dict[str, Any]]], predicate: Callable[[dict[str, Any]], bool], within_s: float = 5
) -> dict[str, Any]:
    deadline = asyncio.get_running_loop().time() + within_s
    while True:
        value = await probe()
        if predicate(value):
            return value
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError(f"condition not met, last value: {value}")
        await asyncio.sleep(0.01)


def new_ids() -> tuple[UUID, UUID]:
    return uuid4(), uuid4()
