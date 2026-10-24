"""Add durable drama episode revisions.

Revision ID: 005
Revises: 004
"""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "005"
down_revision = "004"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.create_table("drama_season_episode_revisions", sa.Column("id", sa.String(36), primary_key=True), sa.Column("episode_id", sa.String(36), sa.ForeignKey("drama_season_episodes.id", ondelete="CASCADE"), nullable=False), sa.Column("revision", sa.Integer(), nullable=False), sa.Column("snapshot", sa.JSON(), nullable=False), sa.Column("created_at", sa.DateTime(), nullable=False))
    op.create_index("ix_drama_season_episode_revisions_episode_id", "drama_season_episode_revisions", ["episode_id"])

def downgrade() -> None:
    op.drop_index("ix_drama_season_episode_revisions_episode_id", table_name="drama_season_episode_revisions")
    op.drop_table("drama_season_episode_revisions")
