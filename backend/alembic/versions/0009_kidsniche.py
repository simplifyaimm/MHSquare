"""Kids Studio tables (kids_*). Additive only: no Tech table is touched.

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-29
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def _ts(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False)


def _fk(name: str, table: str, nullable: bool = False, ondelete: str = "CASCADE") -> sa.Column:
    return sa.Column(name, sa.Uuid(), sa.ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "kids_series",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("age_band", sa.String(20), nullable=False, server_default="3-7"),
        sa.Column("art_style", sa.Text(), nullable=False, server_default=""),
        sa.Column("style_prompt", sa.Text(), nullable=False, server_default=""),
        sa.Column("negative_prompt", sa.Text(), nullable=False, server_default=""),
        sa.Column("music_mood", sa.String(80), nullable=False, server_default=""),
        sa.Column("languages", sa.JSON(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("history", sa.JSON(), nullable=False),
        sa.Column("budget_usd", sa.Float(), nullable=False, server_default="5"),
        sa.Column("meta", sa.JSON(), nullable=False),
        _ts("created_at"),
        _ts("updated_at"),
    )
    op.create_table(
        "kids_characters",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _fk("series_id", "kids_series"),
        sa.Column("slug", sa.String(40), nullable=False),
        sa.Column("name_en", sa.String(80), nullable=False),
        sa.Column("name_hi", sa.String(80), nullable=False, server_default=""),
        sa.Column("role", sa.String(20), nullable=False, server_default="supporting"),
        sa.Column("age", sa.Integer(), nullable=True),
        sa.Column("traits", sa.JSON(), nullable=False),
        sa.Column("speech_style", sa.Text(), nullable=False, server_default=""),
        sa.Column("catchphrases", sa.JSON(), nullable=False),
        sa.Column("visual_descriptor", sa.Text(), nullable=False, server_default=""),
        sa.Column("outfits", sa.JSON(), nullable=False),
        sa.Column("svg_rig", sa.Text(), nullable=False, server_default=""),
        sa.Column("design", sa.JSON(), nullable=False),
        sa.Column("voices", sa.JSON(), nullable=False),
        sa.Column("recurring", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("locked", sa.Boolean(), nullable=False, server_default=sa.false()),
        _ts("created_at"),
        _ts("updated_at"),
    )
    op.create_index("ix_kids_characters_series_id", "kids_characters", ["series_id"])
    op.create_table(
        "kids_episodes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _fk("series_id", "kids_series"),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("title_en", sa.String(160), nullable=False, server_default=""),
        sa.Column("title_hi", sa.String(160), nullable=False, server_default=""),
        sa.Column("topic", sa.Text(), nullable=False, server_default=""),
        sa.Column("objective", sa.Text(), nullable=False, server_default=""),
        sa.Column("theme", sa.String(40), nullable=True),
        sa.Column("settings", sa.JSON(), nullable=False),
        sa.Column("cast", sa.JSON(), nullable=False),
        sa.Column("stage", sa.String(20), nullable=False, server_default="idea"),
        sa.Column("stages", sa.JSON(), nullable=False),
        sa.Column("budget_usd", sa.Float(), nullable=False, server_default="5"),
        sa.Column("cost_usd", sa.Float(), nullable=False, server_default="0"),
        sa.Column("paused", sa.Text(), nullable=True),
        _ts("created_at"),
        _ts("updated_at"),
    )
    op.create_index("ix_kids_episodes_series_id", "kids_episodes", ["series_id"])
    op.create_table(
        "kids_scenes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _fk("episode_id", "kids_episodes"),
        sa.Column("order", sa.Integer(), nullable=False),
        sa.Column("act", sa.String(20), nullable=False, server_default=""),
        sa.Column("location", sa.String(120), nullable=False, server_default=""),
        sa.Column("time_of_day", sa.String(20), nullable=False, server_default="day"),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("mood", sa.String(40), nullable=False, server_default=""),
        sa.Column("characters", sa.JSON(), nullable=False),
    )
    op.create_index("ix_kids_scenes_episode_id", "kids_scenes", ["episode_id"])
    op.create_table(
        "kids_shots",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _fk("episode_id", "kids_episodes"),
        _fk("scene_id", "kids_scenes"),
        sa.Column("order", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="6000"),
        sa.Column("shot_type", sa.String(16), nullable=False, server_default="motion"),
        sa.Column("camera", sa.String(16), nullable=False, server_default="medium"),
        sa.Column("action", sa.Text(), nullable=False, server_default=""),
        sa.Column("sfx", sa.String(160), nullable=False, server_default=""),
        sa.Column("characters", sa.JSON(), nullable=False),
        sa.Column("scene_code", sa.JSON(), nullable=False),
        sa.Column("media", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("regen_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cost_usd", sa.Float(), nullable=False, server_default="0"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("meta", sa.JSON(), nullable=False),
    )
    op.create_index("ix_kids_shots_episode_id", "kids_shots", ["episode_id"])
    op.create_index("ix_kids_shots_scene_id", "kids_shots", ["scene_id"])
    op.create_table(
        "kids_lines",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _fk("episode_id", "kids_episodes"),
        _fk("shot_id", "kids_shots", nullable=True, ondelete="SET NULL"),
        sa.Column("scene_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("order", sa.Integer(), nullable=False),
        sa.Column("speaker", sa.String(40), nullable=False),
        sa.Column("text_en", sa.Text(), nullable=False, server_default=""),
        sa.Column("text_hi", sa.Text(), nullable=False, server_default=""),
        sa.Column("delivery", sa.String(40), nullable=False, server_default=""),
        sa.Column("needs_sync", sa.String(4), nullable=True),
        sa.Column("audio", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
    )
    op.create_index("ix_kids_lines_episode_id", "kids_lines", ["episode_id"])
    op.create_index("ix_kids_lines_shot_id", "kids_lines", ["shot_id"])
    op.create_table(
        "kids_renders",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _fk("episode_id", "kids_episodes"),
        sa.Column("language", sa.String(4), nullable=False),
        sa.Column("video_key", sa.String(300), nullable=True),
        sa.Column("srt_key", sa.String(300), nullable=True),
        sa.Column("thumb_key", sa.String(300), nullable=True),
        sa.Column("audio_key", sa.String(300), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("titles", sa.JSON(), nullable=False),
        sa.Column("title", sa.String(160), nullable=False, server_default=""),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("chapters", sa.JSON(), nullable=False),
        sa.Column("made_for_kids", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("published", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        _ts("created_at"),
    )
    op.create_index("ix_kids_renders_episode_id", "kids_renders", ["episode_id"])
    op.create_table(
        "kids_usage_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _fk("episode_id", "kids_episodes", nullable=True),
        sa.Column("series_id", sa.Uuid(), nullable=True),
        sa.Column("stage", sa.String(20), nullable=False),
        sa.Column("provider_type", sa.String(12), nullable=False),
        sa.Column("alias", sa.String(60), nullable=False, server_default=""),
        sa.Column("cost_usd", sa.Float(), nullable=False, server_default="0"),
        sa.Column("meta", sa.JSON(), nullable=False),
        _ts("created_at"),
    )
    op.create_index("ix_kids_usage_events_episode_id", "kids_usage_events", ["episode_id"])


def downgrade() -> None:
    for t in ("kids_usage_events", "kids_renders", "kids_lines", "kids_shots", "kids_scenes", "kids_episodes",
              "kids_characters", "kids_series"):  # fmt: skip
        op.drop_table(t)
