"""Add durable drama season planning tables.

Revision ID: 002
Revises: 001
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "002"
down_revision = "001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "drama_season_plans",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("premise", sa.Text(), nullable=False),
        sa.Column("genre", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("episode_count", sa.Integer(), nullable=False),
        sa.Column("episode_duration_seconds", sa.Integer(), nullable=False, server_default="90"),
        sa.Column("aspect_ratio", sa.String(length=10), nullable=False, server_default="9:16"),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="draft"),
        sa.Column("paused_from_status", sa.String(length=40), nullable=True),
        sa.Column("control_reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_drama_season_plans_project_id", "drama_season_plans", ["project_id"])
    op.create_index("ix_drama_season_plans_status", "drama_season_plans", ["status"])
    op.create_table(
        "drama_season_episodes",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("season_plan_id", sa.String(length=36), nullable=False),
        sa.Column("episode_number", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="pending"),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["season_plan_id"], ["drama_season_plans.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("season_plan_id", "episode_number", name="uq_season_episode_number"),
    )
    op.create_index(
        "ix_drama_season_episodes_season_plan_id", "drama_season_episodes", ["season_plan_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_drama_season_episodes_season_plan_id", table_name="drama_season_episodes")
    op.drop_table("drama_season_episodes")
    op.drop_index("ix_drama_season_plans_status", table_name="drama_season_plans")
    op.drop_index("ix_drama_season_plans_project_id", table_name="drama_season_plans")
    op.drop_table("drama_season_plans")
