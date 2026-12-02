"""Tables of the `ai` schema. The Alembic migrations under app/migrations create exactly these; a test compares them."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

SCHEMA = "ai"

# JSONB on Postgres; plain JSON where the unit tests run (SQLite).
Json = JSON().with_variant(JSONB(), "postgresql")

_ACTIVE = "status IN ('queued', 'running')"


class Base(DeclarativeBase):
    metadata = MetaData(
        schema=SCHEMA,
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "pk": "pk_%(table_name)s",
        },
    )


class JobRow(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint("task IN ('generate', 'edit')", name="task"),
        CheckConstraint("status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')", name="status"),
        CheckConstraint("language IN ('vi', 'en')", name="language"),
        # One AI change at a time per project: two generations racing into the same document would each be undone
        # by the other's snapshot.
        Index(
            "uq_jobs_active_project",
            "project_id",
            unique=True,
            postgresql_where=text(_ACTIVE),
            sqlite_where=text(_ACTIVE),
        ),
        Index("ix_jobs_user_created", "user_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    project_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    user_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    task: Mapped[str] = mapped_column(String(16), nullable=False)
    targets: Mapped[list[str]] = mapped_column(Json, nullable=False)
    diagram_id: Mapped[str | None] = mapped_column(String(64))
    # Revision 0004: generate into named diagrams, `{"usecase": "<key>", "class": "<key>"}`.
    diagram_ids: Mapped[dict[str, str] | None] = mapped_column(Json)
    language: Mapped[str] = mapped_column(String(8), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    stage: Mapped[str] = mapped_column(String(32), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    # SHA-256 of the prompt as the model receives it, so repeated requests can be counted without the raw text.
    prompt_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    anonymized: Mapped[bool] = mapped_column(Boolean, nullable=False)
    # prompt | request | previous-job | instruction (revision 0002); the text itself is not stored twice.
    requirements_source: Mapped[str | None] = mapped_column(String(16))
    input_chars: Mapped[int] = mapped_column(Integer, nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(32), nullable=False)
    model_alias: Mapped[str] = mapped_column(String(64), nullable=False)
    # Returned by the collaboration service on apply: the before-AI snapshot ("undo the AI change") and the change
    # set it computed by comparing the IR before and after. No model-written prose (summary, explanation) is ever
    # stored; the model's only output is the diagram itself (final_ir).
    snapshot_id: Mapped[UUID | None] = mapped_column(Uuid)
    change_set: Mapped[list[dict[str, Any]] | None] = mapped_column(Json)
    # Revision 0005: mild lint errors a succeeded job was applied with (uml_schema lint entries); None when none.
    warnings: Mapped[list[dict[str, Any]] | None] = mapped_column(Json)
    # Revision 0006: the diagrams a succeeded job applied, `[{"diagramId", "type", "ir"}]` in apply order — the IR
    # after repair and deterministic fixes, as sent to the collaboration service. None for jobs that applied nothing
    # (and for jobs older than the revision).
    final_ir: Mapped[list[dict[str, Any]] | None] = mapped_column(Json)
    # Revision 0008: asked to stop for review before apply, and what it proposed — `{"plan", "changeSet",
    # "diagrams", "reviewAt", "expiresAt"}` — kept after the decision, so discarded proposals can be studied too.
    review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    proposal: Mapped[dict[str, Any] | None] = mapped_column(Json)
    # Revision 0009: an edit message split into steps, `[{"index", "text", "status"}]` (domain.job.EditStepStatus),
    # updated as the steps run; None when the edit ran as one instruction (and for every generate).
    edit_steps: Mapped[list[dict[str, Any]] | None] = mapped_column(Json)
    error: Mapped[dict[str, Any] | None] = mapped_column(Json)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    steps: Mapped[list[JobStepRow]] = relationship(
        back_populates="job", order_by="JobStepRow.seq", cascade="all, delete-orphan", lazy="selectin"
    )


class JobStepRow(Base):
    """One model call: the first attempt at a diagram, one repair round of it, or the split of an edit message into
    steps (`edit_split`, revision 0009)."""

    __tablename__ = "job_steps"
    __table_args__ = (
        UniqueConstraint("job_id", "seq", name="uq_job_steps_job_seq"),
        CheckConstraint("step IN ('usecase', 'class', 'edit', 'edit_split')", name="step"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    job_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey(f"{SCHEMA}.jobs.id", ondelete="CASCADE"), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    step: Mapped[str] = mapped_column(String(16), nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False)
    # Revision 0002: the alias asked for (`model` is what answered), what became of the call, and why it failed.
    requested_model: Mapped[str | None] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    # Revision 0007: widened to 32 for "accepted-with-warnings" (22 characters).
    outcome: Mapped[str | None] = mapped_column(String(32))
    error_code: Mapped[str | None] = mapped_column(String(64))
    tokens_in: Mapped[int] = mapped_column(Integer, nullable=False)
    tokens_out: Mapped[int] = mapped_column(Integer, nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    lint_errors: Mapped[list[dict[str, Any]]] = mapped_column(Json, nullable=False)
    fixes: Mapped[list[str]] = mapped_column(Json, nullable=False)
    # Revision 0003: answered from LiteLLM's cache (not charged to the quota), LiteLLM's cost, fallback answered.
    cache_hit: Mapped[bool | None] = mapped_column(Boolean)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    fallback: Mapped[bool | None] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    job: Mapped[JobRow] = relationship(back_populates="steps")
