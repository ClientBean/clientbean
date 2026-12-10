"""Add custom_keywords to discovery_runs

Revision ID: 0002_custom_keywords
Revises: 0001_initial_and_extensions
Create Date: 2026-12-09
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002_custom_keywords"
down_revision = "0001_initial_and_extensions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    cols = {c["name"] for c in insp.get_columns("discovery_runs")}
    if "custom_keywords" not in cols:
        json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
        op.add_column(
            "discovery_runs",
            sa.Column("custom_keywords", json_type),
        )


def downgrade() -> None:
    op.drop_column("discovery_runs", "custom_keywords")
