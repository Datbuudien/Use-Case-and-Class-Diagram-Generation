"""Room for the step outcome "accepted-with-warnings" (22 characters) in a column that held 16.

Revision ID: 0007
Revises: 0006
Create Date: 2026-10-22
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

SCHEMA = "ai"


def upgrade() -> None:
    op.alter_column(
        "job_steps", "outcome", type_=sa.String(32), existing_type=sa.String(16), existing_nullable=True, schema=SCHEMA
    )


def downgrade() -> None:
    # Values longer than 16 characters cannot go back; they become the plain outcome they qualify.
    op.execute("UPDATE ai.job_steps SET outcome = 'accepted' WHERE outcome = 'accepted-with-warnings'")
    op.alter_column(
        "job_steps", "outcome", type_=sa.String(16), existing_type=sa.String(32), existing_nullable=True, schema=SCHEMA
    )
