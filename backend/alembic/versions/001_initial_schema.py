"""Initial Trendlume schema.

Revision ID: 001
Revises: None
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "001"
down_revision = None
branch_labels = None
depends_on = None


def _schema_tables():
    # Importing the declarative registry keeps this fresh-install baseline and
    # the ORM definition identical. Alembic still issues one CREATE TABLE and
    # CREATE INDEX statement per object; it never calls metadata.create_all.
    import src.models  # noqa: F401
    from src.core.database import Base

    # Revision 001 is a historical baseline.  Newer tables must be created by
    # their own migration rather than leaking into a fresh 001 installation.
    return [
        table
        for table in Base.metadata.sorted_tables
        if table.name
        not in {
            "drama_season_plans",
            "drama_season_episodes",
            "drama_season_script_runs",
            "drama_asset_candidates",
            "drama_season_episode_revisions",
            "drama_continuity_exceptions",
            "scene_generation_records",
        }
    ]


def upgrade() -> None:
    bind = op.get_bind()
    for table in _schema_tables():
        bind.execute(sa.schema.CreateTable(table))
        for index in table.indexes:
            bind.execute(sa.schema.CreateIndex(index))


def downgrade() -> None:
    bind = op.get_bind()
    for table in reversed(_schema_tables()):
        bind.execute(sa.schema.DropTable(table))
