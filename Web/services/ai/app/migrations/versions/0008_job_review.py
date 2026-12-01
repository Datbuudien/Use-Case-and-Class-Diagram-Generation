"""Review before apply: a job asked with `review` stops after the model work with a proposal the person approves or
discards.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-01
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

SCHEMA = "ai"


def upgrade() -> None:
    op.add_column(
        "jobs", sa.Column("review", sa.Boolean(), nullable=False, server_default=sa.text("false")), schema=SCHEMA
    )
    op.add_column("jobs", sa.Column("proposal", postgresql.JSONB(), nullable=True), schema=SCHEMA)


def downgrade() -> None:
    op.drop_column("jobs", "proposal", schema=SCHEMA)
    op.drop_column("jobs", "review", schema=SCHEMA)
