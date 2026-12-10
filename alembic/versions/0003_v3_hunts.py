"""v3: custom hunts, demand posts, activity feed, pipeline

Revision ID: 0003_v3_hunts
Revises: 0002_custom_keywords
"""
from alembic import op

from app.core.database import ensure_schema

revision = "0003_v3_hunts"
down_revision = "0002_custom_keywords"
branch_labels = None
depends_on = None


def upgrade() -> None:
    ensure_schema(op.get_bind())


def downgrade() -> None:
    # v3 only adds tables and nullable columns; v2 ignores them.
    pass
