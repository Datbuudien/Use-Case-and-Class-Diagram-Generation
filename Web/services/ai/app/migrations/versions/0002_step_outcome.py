"""Model call details on steps (requested model, outcome, error code) and where an edit's requirements came from.

Revision ID: 0002
Revises: 0001
Create Date: 2026-10-18
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

SCHEMA = "ai"


def upgrade() -> None:
    # Nullable: steps written before this revision (stub runs) have none of these.
    op.add_column("job_steps", sa.Column("requested_model", sa.String(64), nullable=True), schema=SCHEMA)
    op.add_column("job_steps", sa.Column("outcome", sa.String(16), nullable=True), schema=SCHEMA)
    op.add_column("job_steps", sa.Column("error_code", sa.String(64), nullable=True), schema=SCHEMA)
    op.add_column("jobs", sa.Column("requirements_source", sa.String(16), nullable=True), schema=SCHEMA)


def downgrade() -> None:
    op.drop_column("jobs", "requirements_source", schema=SCHEMA)
    op.drop_column("job_steps", "error_code", schema=SCHEMA)
    op.drop_column("job_steps", "outcome", schema=SCHEMA)
    op.drop_column("job_steps", "requested_model", schema=SCHEMA)
