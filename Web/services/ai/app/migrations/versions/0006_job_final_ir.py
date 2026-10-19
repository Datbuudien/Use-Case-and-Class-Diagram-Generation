"""The diagrams a succeeded job applied, kept for analysis of the model's output.

Revision ID: 0006
Revises: 0005
Create Date: 2026-10-19
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

SCHEMA = "ai"


def upgrade() -> None:
    op.add_column("jobs", sa.Column("final_ir", postgresql.JSONB(), nullable=True), schema=SCHEMA)


def downgrade() -> None:
    op.drop_column("jobs", "final_ir", schema=SCHEMA)
