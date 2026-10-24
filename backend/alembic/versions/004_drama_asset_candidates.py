"""Add durable drama asset candidates.

Revision ID: 004
Revises: 003
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "004"
down_revision = "003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "drama_asset_candidates",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "season_plan_id",
            sa.String(36),
            sa.ForeignKey("drama_season_plans.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("normalized_name", sa.String(160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("episode_numbers", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("evidence", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("status", sa.String(30), nullable=False, server_default="draft"),
        sa.Column("linked_resource_id", sa.String(36)),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint(
            "season_plan_id", "kind", "normalized_name", name="uq_drama_asset_candidate"
        ),
    )
    op.create_index(
        "ix_drama_asset_candidates_season_plan_id", "drama_asset_candidates", ["season_plan_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_drama_asset_candidates_season_plan_id", table_name="drama_asset_candidates")
    op.drop_table("drama_asset_candidates")
