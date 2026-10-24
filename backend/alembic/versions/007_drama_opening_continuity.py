"""Persist the generated handoff from a previous episode hook.

Revision ID: 007
Revises: 006
"""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "007"
down_revision = "006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "drama_season_episodes",
        sa.Column("opening_continuity", sa.Text(), nullable=False, server_default=""),
    )


def downgrade() -> None:
    op.drop_column("drama_season_episodes", "opening_continuity")
