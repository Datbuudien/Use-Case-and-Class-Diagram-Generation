"""Mild lint errors a succeeded job was applied with.

Revision ID: 0005
Revises: 0004
Create Date: 2026-10-19
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

SCHEMA = "ai"


def upgrade() -> None:
    op.add_column("jobs", sa.Column("warnings", postgresql.JSONB(), nullable=True), schema=SCHEMA)


def downgrade() -> None:
    op.drop_column("jobs", "warnings", schema=SCHEMA)
