"""Persist recoverable scene-generation outputs.

Revision ID: 009
Revises: 008
"""

from alembic import op
import sqlalchemy as sa


revision = "009"
down_revision = "008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "scene_generation_records",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("task_id", sa.String(length=36), sa.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("scene_id", sa.String(length=36), sa.ForeignKey("scenes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("job_id", sa.String(length=36), sa.ForeignKey("workflow_jobs.id", ondelete="SET NULL")),
        sa.Column("stage", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("asset_id", sa.String(length=36), sa.ForeignKey("assets.id", ondelete="SET NULL")),
        sa.Column("asset_url", sa.String(length=1000)),
        sa.Column("file_path", sa.String(length=500)),
        sa.Column("sha256", sa.String(length=64)),
        sa.Column("metadata", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("error_message", sa.Text()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("scene_id", "stage", name="uq_scene_generation_stage"),
    )
    op.create_index("ix_scene_generation_records_task_id", "scene_generation_records", ["task_id"])
    op.create_index("ix_scene_generation_records_scene_id", "scene_generation_records", ["scene_id"])
    op.create_index("ix_scene_generation_records_job_id", "scene_generation_records", ["job_id"])


def downgrade() -> None:
    op.drop_table("scene_generation_records")
