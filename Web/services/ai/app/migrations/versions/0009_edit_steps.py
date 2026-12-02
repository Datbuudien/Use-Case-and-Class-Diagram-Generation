"""Split edits: an edit message asking for several changes runs as steps; the job keeps them, and the model call that
split the message is a job step of its own (`edit_split`).

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-02
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

SCHEMA = "ai"


def upgrade() -> None:
    op.add_column("jobs", sa.Column("edit_steps", postgresql.JSONB(), nullable=True), schema=SCHEMA)
    op.drop_constraint("ck_job_steps_step", "job_steps", schema=SCHEMA, type_="check")
    op.create_check_constraint(
        "ck_job_steps_step", "job_steps", "step IN ('usecase', 'class', 'edit', 'edit_split')", schema=SCHEMA
    )


def downgrade() -> None:
    op.execute("DELETE FROM ai.job_steps WHERE step = 'edit_split'")
    op.drop_constraint("ck_job_steps_step", "job_steps", schema=SCHEMA, type_="check")
    op.create_check_constraint("ck_job_steps_step", "job_steps", "step IN ('usecase', 'class', 'edit')", schema=SCHEMA)
    op.drop_column("jobs", "edit_steps", schema=SCHEMA)
