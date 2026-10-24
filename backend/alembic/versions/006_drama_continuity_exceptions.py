"""Add auditable drama continuity exceptions.

Revision ID: 006
Revises: 005
"""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "006"
down_revision = "005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "drama_continuity_exceptions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("season_plan_id", sa.String(36), sa.ForeignKey("drama_season_plans.id", ondelete="CASCADE"), nullable=False),
        sa.Column("issue_key", sa.String(160), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("episode_numbers", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_drama_continuity_exceptions_season_plan_id", "drama_continuity_exceptions", ["season_plan_id"])


def downgrade() -> None:
    op.drop_index("ix_drama_continuity_exceptions_season_plan_id", table_name="drama_continuity_exceptions")
    op.drop_table("drama_continuity_exceptions")
