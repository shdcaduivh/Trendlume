from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.core.database import Base


def _now() -> datetime:
    return datetime.now(UTC)


class DramaSeasonPlanModel(Base):
    __tablename__ = "drama_season_plans"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    premise: Mapped[str] = mapped_column(Text, nullable=False)
    genre: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    episode_count: Mapped[int] = mapped_column(Integer, nullable=False)
    episode_duration_seconds: Mapped[int] = mapped_column(Integer, default=90, nullable=False)
    aspect_ratio: Mapped[str] = mapped_column(String(10), default="9:16", nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="draft", nullable=False, index=True)
    paused_from_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    control_reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    revision: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    script_generation_status: Mapped[str] = mapped_column(
        String(40), default="idle", nullable=False
    )
    script_generation_error: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now, onupdate=_now, nullable=False
    )
    episodes: Mapped[list[DramaSeasonEpisodeModel]] = relationship(
        cascade="all, delete-orphan",
        order_by="DramaSeasonEpisodeModel.episode_number",
        lazy="selectin",
    )


class DramaSeasonEpisodeModel(Base):
    __tablename__ = "drama_season_episodes"
    __table_args__ = (
        UniqueConstraint("season_plan_id", "episode_number", name="uq_season_episode_number"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    season_plan_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("drama_season_plans.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    episode_number: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    synopsis: Mapped[str] = mapped_column(Text, default="", nullable=False)
    core_conflict: Mapped[str] = mapped_column(Text, default="", nullable=False)
    turning_point: Mapped[str] = mapped_column(Text, default="", nullable=False)
    ending_hook: Mapped[str] = mapped_column(Text, default="", nullable=False)
    opening_continuity: Mapped[str] = mapped_column(Text, default="", nullable=False)
    scenes: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    script_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="pending", nullable=False)
    revision: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now, onupdate=_now, nullable=False
    )


class DramaSeasonScriptRunModel(Base):
    __tablename__ = "drama_season_script_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    season_plan_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("drama_season_plans.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(40), default="running", nullable=False)
    model_name: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    prompt_version: Mapped[str] = mapped_column(
        String(40), default="drama-season-v1", nullable=False
    )
    input_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    result_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    error_message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class DramaSeasonEpisodeRevisionModel(Base):
    __tablename__ = "drama_season_episode_revisions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    episode_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("drama_season_episodes.id", ondelete="CASCADE"), index=True
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)


class DramaContinuityExceptionModel(Base):
    __tablename__ = "drama_continuity_exceptions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    season_plan_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("drama_season_plans.id", ondelete="CASCADE"), index=True
    )
    issue_key: Mapped[str] = mapped_column(String(160), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    episode_numbers: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
