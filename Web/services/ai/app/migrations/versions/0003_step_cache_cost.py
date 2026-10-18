"""Cache hit, LiteLLM cost and fallback on every step: the backfill source for usage events that never left.

Revision ID: 0003
Revises: 0002
Create Date: 2026-10-18
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

SCHEMA = "ai"


def upgrade() -> None:
    op.add_column("job_steps", sa.Column("cache_hit", sa.Boolean(), nullable=True), schema=SCHEMA)
    op.add_column("job_steps", sa.Column("cost_usd", sa.Numeric(12, 6), nullable=True), schema=SCHEMA)
    op.add_column("job_steps", sa.Column("fallback", sa.Boolean(), nullable=True), schema=SCHEMA)


def downgrade() -> None:
    op.drop_column("job_steps", "fallback", schema=SCHEMA)
    op.drop_column("job_steps", "cost_usd", schema=SCHEMA)
    op.drop_column("job_steps", "cache_hit", schema=SCHEMA)
