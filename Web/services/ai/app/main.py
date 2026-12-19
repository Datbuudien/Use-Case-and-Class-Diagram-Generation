"""FastAPI application: wiring, start-up recovery and health."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.api import problems
from app.api.deps import Services
from app.api.export import router as export_router
from app.api.jobs import router as jobs_router
from app.api.requirements import router as requirements_router
from app.auth.jwks import JwksVerifier
from app.clients.collab import CollabClient
from app.clients.litellm import LiteLLMClient
from app.clients.project import ProjectClient
from app.contract import PROMPT_VERSION, SCHEMA_VERSION
from app.db.engine import create_engine, migrate, session_factory
from app.db.repository import JobRepository
from app.domain.job import ErrorCode
from app.jobs.bus import EventBus
from app.jobs.runner import JobRunner
from app.jobs.service import JobService
from app.pipeline.base import Pipeline
from app.pipeline.edit_split import SPLIT_PROMPT_VERSION
from app.pipeline.model_pipeline import ModelPipeline
from app.pipeline.stub import StubPipeline
from app.settings import Settings, get_settings
from app.usage.events import Events, NoEvents, RabbitEvents
from app.usage.meter import Meter, Prices
from app.usage.quota import Quota
from app.writer.ft_prompt import WRITER_FT_SHA256, WRITER_FT_VERSION, load_ft_prompt
from app.writer.prompts import few_shots
from app.writer.service import WriterService

log = logging.getLogger("app")


def _configure_logging() -> None:
    if not logging.getLogger().handlers:
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


def _build_pipeline(settings: Settings, http: httpx.AsyncClient, collab: CollabClient, meter: Meter) -> Pipeline:
    if settings.pipeline == "stub":
        log.warning("Pipeline is the stub: no model is called and nothing is applied to documents")
        return StubPipeline(delay_s=settings.stub_step_delay_s)
    api_key = settings.litellm_api_key.get_secret_value() if settings.litellm_api_key else None
    llm = LiteLLMClient(
        http,
        base_url=settings.litellm_base_url,
        api_key=api_key,
        alias=settings.model_alias,
        timeout_s=settings.model_timeout_s,
        max_tokens=settings.max_tokens,
    )
    # The edit splitter is the requirements writer's model (alias uml-writer), never the fine-tuned one.
    splitter = (
        LiteLLMClient(
            http,
            base_url=settings.litellm_base_url,
            api_key=api_key,
            alias=settings.writer_alias,
            timeout_s=settings.edit_split_timeout_s,
            max_tokens=settings.edit_split_max_tokens,
        )
        if settings.edit_split
        else None
    )
    return ModelPipeline(
        llm,
        collab,
        max_repair_rounds=settings.max_repair_rounds,
        autofix=settings.autofix,
        max_output_bytes=settings.max_output_bytes,
        meter=meter,
        splitter=splitter,
        store_raw_prompt=settings.store_raw_prompt,
    )


def _build_writer(
    settings: Settings, http: httpx.AsyncClient, projects: ProjectClient, quota: Quota, meter: Meter
) -> WriterService:
    """The requirements writer always calls its model, whatever AI_PIPELINE says: the e2e stack answers it with the
    mock behind LiteLLM. Same client code as the fine-tuned model's (thinking off per request, KI-099)."""

    api_key = settings.litellm_api_key.get_secret_value() if settings.litellm_api_key else None

    def client(timeout_s: float, max_tokens: int, alias: str = settings.writer_alias) -> LiteLLMClient:
        return LiteLLMClient(
            http,
            base_url=settings.litellm_base_url,
            api_key=api_key,
            alias=alias,
            timeout_s=timeout_s,
            max_tokens=max_tokens,
        )

    # W15.4: the fine-tuned writer drafts from its training prompt; a missing or altered file stops the start-up here.
    fine_tuned = settings.writer_prompt == WRITER_FT_VERSION
    ft_prompt = load_ft_prompt(settings.writer_ft_prompt_file) if fine_tuned else None
    draft_llm = (
        client(settings.writer_draft_timeout_s, settings.writer_ft_max_tokens, settings.writer_ft_alias)
        if fine_tuned
        else client(settings.writer_draft_timeout_s, settings.writer_draft_max_tokens)
    )
    return WriterService(
        projects=projects,
        quota=quota,
        meter=meter,
        clarify_llm=client(settings.writer_clarify_timeout_s, settings.writer_clarify_max_tokens),
        draft_llm=draft_llm,
        max_prompt_chars=settings.max_prompt_chars,
        prompt_version=settings.writer_prompt,
        self_check=settings.writer_check,
        ft_prompt=ft_prompt,
    )


def _writer_summary(settings: Settings) -> str:
    """The writer part of the start-up line: which model drafts, from which prompt, and whether the check runs."""

    if settings.writer_prompt == WRITER_FT_VERSION:
        return (
            f"writer {settings.writer_alias} (clarify), draft {settings.writer_ft_alias} prompt {WRITER_FT_VERSION} "
            f"sha256 {WRITER_FT_SHA256[:12]}, self-check off"
        )
    check = "on" if settings.writer_check and settings.writer_prompt == "writer-1.1" else "off"
    return f"writer {settings.writer_alias}, prompt {settings.writer_prompt}, self-check {check}"


def create_app(
    settings: Settings | None = None,
    *,
    engine: AsyncEngine | None = None,
    pipeline: Pipeline | None = None,
    redis: Redis | None = None,
    events: Events | None = None,
) -> FastAPI:
    """`engine`, `pipeline`, `redis` and `events` let tests supply their own; in the container they come from
    settings."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        _configure_logging()
        s = settings or get_settings()
        own_engine = engine is None
        if own_engine and s.run_migrations:
            await migrate(s.database_url)
        db = create_engine(s.database_url) if engine is None else engine
        repo = JobRepository(session_factory(db))
        interrupted = await repo.fail_interrupted(
            {"code": ErrorCode.INTERRUPTED.value, "message": "the service restarted while the job was in progress"}
        )
        if interrupted:
            log.warning("Marked %d unfinished job(s) as interrupted", interrupted)

        http = httpx.AsyncClient(timeout=httpx.Timeout(s.http_timeout_s))
        own_redis = redis is None
        cache = Redis.from_url(s.redis_url, socket_timeout=2, socket_connect_timeout=2) if redis is None else redis
        quota = Quota(cache, default_limit=s.daily_token_quota)
        publisher: Events
        rabbit: RabbitEvents | None = None
        if events is not None:
            publisher = events
        elif s.rabbitmq_url is not None:
            rabbit = RabbitEvents(s.rabbitmq_url.get_secret_value())
            await rabbit.start()
            publisher = rabbit
        else:
            log.warning("RABBITMQ_URL not set: usage and job events are not published")
            publisher = NoEvents()
        meter = Meter(quota, publisher, Prices(s.notional_price_in_per_mtok, s.notional_price_out_per_mtok))
        collab = CollabClient(http, base_url=s.collab_internal_url, internal_token=s.internal_token.get_secret_value())
        bus = EventBus(s.event_retention_s)
        runner = JobRunner(
            repo,
            bus,
            pipeline or _build_pipeline(s, http, collab, meter),
            concurrency=s.worker_concurrency,
            job_timeout_s=s.job_timeout_s,
            events=publisher,
            review_ttl_s=s.review_ttl_s,
            review_sweep_s=s.review_sweep_s,
        )
        projects = ProjectClient(
            http, base_url=s.project_internal_url, internal_token=s.internal_token.get_secret_value()
        )
        verifier = JwksVerifier(http, jwks_url=s.jwks_url, issuer=s.jwt_issuer, audience=s.jwt_audience)
        app.state.services = Services(
            settings=s,
            jobs=JobService(s, repo, runner, projects, quota),
            bus=bus,
            verifier=verifier,
            projects=projects,
            collab=collab,
            writer=_build_writer(s, http, projects, quota, meter),
        )
        app.state.engine = db
        await runner.start()
        examples = few_shots()  # a tampered example stops the start-up here, not the first draft
        log.info(
            "AI service ready: prompt version %s, IR schema %s, pipeline %s, model alias %s, %d worker(s); "
            "%s, examples %s; edit split %s",
            PROMPT_VERSION,
            SCHEMA_VERSION,
            s.pipeline,
            s.model_alias,
            s.worker_concurrency,
            _writer_summary(s),
            ",".join(f"{e.language}:{e.source_id}" for e in examples.values()),
            f"on ({SPLIT_PROMPT_VERSION})" if s.edit_split and s.pipeline == "model" else "off",
        )
        try:
            yield
        finally:
            await runner.stop()
            if rabbit is not None:
                await rabbit.close()
            if own_redis:
                await cache.aclose()
            await http.aclose()
            if own_engine:
                await db.dispose()

    app = FastAPI(title="UML AI service", version="0.1.0", lifespan=lifespan)
    problems.install(app)
    app.include_router(jobs_router)
    app.include_router(requirements_router)
    app.include_router(export_router)

    @app.get("/health", include_in_schema=False)
    async def health() -> JSONResponse:
        try:
            async with app.state.engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        except Exception:
            log.exception("Health check: database unreachable")
            return JSONResponse({"status": "down"}, status_code=503)
        return JSONResponse({"status": "ok", "promptVersion": PROMPT_VERSION})

    return app


app = create_app()
