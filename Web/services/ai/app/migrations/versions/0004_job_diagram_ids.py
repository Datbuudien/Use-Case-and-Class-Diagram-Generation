"""The diagram each generated kind is written into (editor's "new tabs").

Revision ID: 0004
Revises: 0003
Create Date: 2026-10-18
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

SCHEMA = "ai"


def upgrade() -> None:
    op.add_column("jobs", sa.Column("diagram_ids", postgresql.JSONB(), nullable=True), schema=SCHEMA)


def downgrade() -> None:
    op.drop_column("jobs", "diagram_ids", schema=SCHEMA)
