"""Add editable drama scripts and generation audit records.

Revision ID: 003
Revises: 002
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "003"
down_revision = "002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("drama_season_plans") as batch:
        batch.add_column(
            sa.Column(
                "script_generation_status", sa.String(40), nullable=False, server_default="idle"
            )
        )
        batch.add_column(
            sa.Column("script_generation_error", sa.Text(), nullable=False, server_default="")
        )
    with op.batch_alter_table("drama_season_episodes") as batch:
        batch.add_column(sa.Column("synopsis", sa.Text(), nullable=False, server_default=""))
        batch.add_column(sa.Column("core_conflict", sa.Text(), nullable=False, server_default=""))
        batch.add_column(sa.Column("turning_point", sa.Text(), nullable=False, server_default=""))
        batch.add_column(sa.Column("ending_hook", sa.Text(), nullable=False, server_default=""))
        batch.add_column(sa.Column("scenes", sa.JSON(), nullable=False, server_default="[]"))
        batch.add_column(sa.Column("script_text", sa.Text(), nullable=False, server_default=""))
        batch.add_column(sa.Column("revision", sa.Integer(), nullable=False, server_default="1"))
    op.create_table(
        "drama_season_script_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "season_plan_id",
            sa.String(36),
            sa.ForeignKey("drama_season_plans.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("model_name", sa.String(255), nullable=False),
        sa.Column("prompt_version", sa.String(40), nullable=False),
        sa.Column("input_summary", sa.Text(), nullable=False),
        sa.Column("result_summary", sa.Text(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
    )
    op.create_index(
        "ix_drama_season_script_runs_season_plan_id", "drama_season_script_runs", ["season_plan_id"]
    )


def downgrade() -> None:
    op.drop_index(
        "ix_drama_season_script_runs_season_plan_id", table_name="drama_season_script_runs"
    )
    op.drop_table("drama_season_script_runs")
