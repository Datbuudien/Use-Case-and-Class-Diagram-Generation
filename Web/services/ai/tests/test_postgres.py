"""Against a real Postgres: the Alembic migration builds exactly the tables the code maps, under a role that owns
only the `ai` schema (as infra/postgres/init creates it), and the partial unique index keeps one active job per
project. Needs a Docker daemon; without one the test is skipped and says so."""

from __future__ import annotations

from collections.abc import Iterator
from uuid import uuid4

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import create_async_engine

from app.db.engine import migrate, session_factory
from app.db.models import Base
from app.db.repository import ActiveJobExists, JobRepository, NewJob, StepRecord

pytestmark = pytest.mark.postgres

ROLE_PASSWORD = "ai-test-password"


@pytest.fixture(scope="module")
def postgres_url() -> Iterator[str]:
    try:
        from testcontainers.community.postgres import PostgresContainer

        container = PostgresContainer("postgres:16.15-alpine", driver=None)
        container.start()
    except Exception as error:  # no Docker daemon, image cannot be pulled, …
        pytest.skip(f"Postgres container unavailable: {type(error).__name__}: {error}")
    try:
        # Same shape as infra/postgres/init/01-schemas.sh.
        setup = (
            f"CREATE ROLE ai_svc LOGIN PASSWORD '{ROLE_PASSWORD}'; "
            "CREATE SCHEMA ai AUTHORIZATION ai_svc; "
            "ALTER ROLE ai_svc SET search_path = ai; "
            "REVOKE CREATE ON SCHEMA public FROM PUBLIC;"
        )
        result = container.exec(
            ["psql", "-v", "ON_ERROR_STOP=1", "-U", container.username, "-d", container.dbname, "-c", setup]
        )
        assert result.exit_code == 0, result.output
        host, port = container.get_container_host_ip(), container.get_exposed_port(5432)
        yield f"postgresql+asyncpg://ai_svc:{ROLE_PASSWORD}@{host}:{port}/{container.dbname}"
    finally:
        container.stop()


def _job(project_id=None) -> NewJob:
    return NewJob(
        project_id=project_id or uuid4(),
        user_id=uuid4(),
        task="generate",
        targets=["usecase", "class"],
        diagram_id=None,
        language="vi",
        prompt="Hệ thống thư viện",
        prompt_hash="0" * 64,
        anonymized=True,
        input_chars=17,
        prompt_version="1.2.0",
        model_alias="uml-default",
    )


async def test_migration_matches_models_and_repository_round_trip(postgres_url: str):
    await migrate(postgres_url)
    await migrate(postgres_url)  # a second start finds nothing to do

    # With the role's search_path (`ai`) as the default schema the tables would reflect without a schema and never
    # match the models, which name it; the comparison runs on connections that start in `public`.
    inspector_engine = create_async_engine(postgres_url, connect_args={"server_settings": {"search_path": "public"}})
    try:
        async with inspector_engine.connect() as connection:

            def include_name(name, type_, parent_names):
                return name == "ai" if type_ == "schema" else name != "alembic_version"

            def diff(sync_connection):
                context = MigrationContext.configure(
                    sync_connection,
                    opts={"include_schemas": True, "include_name": include_name, "compare_type": True},
                )
                return sorted(inspect(sync_connection).get_table_names(schema="ai")), compare_metadata(
                    context, Base.metadata
                )

            tables, differences = await connection.run_sync(diff)
            assert tables == ["alembic_version", "job_steps", "jobs"]
            assert differences == []
    finally:
        await inspector_engine.dispose()

    engine = create_async_engine(postgres_url)
    try:
        repo = JobRepository(session_factory(engine))
        project_id = uuid4()
        row = await repo.create(_job(project_id))
        with pytest.raises(ActiveJobExists):
            await repo.create(_job(project_id))

        assert await repo.start(row.id)
        await repo.add_step(row.id, StepRecord("usecase", 0, "stub", lint_errors=[{"code": "cycle", "path": "x"}]))
        await repo.add_step(row.id, StepRecord("usecase", 1, "stub", tokens_in=10, tokens_out=20, latency_ms=5))
        # The longest outcome: a mild-lint acceptance once overflowed VARCHAR(16) and failed the job as `internal`.
        await repo.add_step(row.id, StepRecord("class", 0, "stub", outcome="accepted-with-warnings"))
        change_set = [{"op": "added", "diagram": "usecase", "kind": "actor", "ref": "a1", "name": "Thủ thư"}]
        final_ir = [{"diagramId": "kDiagram0001", "type": "usecase", "ir": {"schemaVersion": "1.2"}}]
        assert await repo.succeed(row.id, uuid4(), change_set, final_ir=final_ir)
        assert not await repo.cancel(row.id)

        stored = await repo.get(row.id)
        assert stored is not None
        assert stored.status == "succeeded"
        assert stored.change_set == change_set
        assert stored.final_ir == final_ir
        assert [(s.seq, s.attempt, s.lint_errors, s.outcome) for s in stored.steps] == [
            (1, 0, [{"code": "cycle", "path": "x"}], None),
            (2, 1, [], None),
            (3, 0, [], "accepted-with-warnings"),
        ]
        assert stored.created_at.tzinfo is not None
        # A finished job frees the project.
        await repo.create(_job(project_id))

        async with engine.connect() as connection:
            jsonb = await connection.scalar(
                text(
                    "SELECT data_type FROM information_schema.columns"
                    " WHERE table_schema = 'ai' AND column_name = 'change_set'"
                )
            )
        assert jsonb == "jsonb"
    finally:
        await engine.dispose()
