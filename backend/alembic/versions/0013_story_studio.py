"""Story Studio: cast, locations, stories, lines, scenes and the TTS cache.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-06
"""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def _ts(name: str = "created_at") -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False)


def upgrade() -> None:
    op.create_table(
        "story_characters",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("channel", sa.String(40), nullable=False, index=True),
        sa.Column("slug", sa.String(40), nullable=False, unique=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("traits", sa.JSON(), nullable=False),
        sa.Column("voice", sa.JSON(), nullable=False),
        sa.Column("bible", sa.JSON(), nullable=False),
        sa.Column("locked", sa.Boolean(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        _ts(),
        _ts("updated_at"),
    )
    op.create_table(
        "story_locations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("channel", sa.String(40), nullable=False, index=True),
        sa.Column("slug", sa.String(40), nullable=False, unique=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("template", sa.String(40), nullable=False),
        sa.Column("params", sa.JSON(), nullable=False),
        _ts(),
    )
    op.create_table(
        "stories",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("channel", sa.String(40), nullable=False, index=True),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("language", sa.String(8), nullable=False),
        sa.Column("target_s", sa.Integer(), nullable=False),
        sa.Column("brief", sa.Text(), nullable=False),
        sa.Column("premises", sa.JSON(), nullable=False),
        sa.Column("premise", sa.JSON(), nullable=False),
        sa.Column("outline", sa.JSON(), nullable=False),
        sa.Column("screenplay", sa.JSON(), nullable=False),
        sa.Column("judge", sa.JSON(), nullable=False),
        sa.Column("fingerprint", sa.JSON(), nullable=False),
        sa.Column("stages", sa.JSON(), nullable=False),
        sa.Column("stage", sa.String(16), nullable=False),
        sa.Column("cost_usd", sa.Float(), nullable=False),
        sa.Column("budget_usd", sa.Float(), nullable=False),
        sa.Column("animatic_key", sa.String(300)),
        sa.Column("final_key", sa.String(300)),
        sa.Column("srt_key", sa.String(300)),
        sa.Column("finished", sa.Boolean(), nullable=False),
        sa.Column("meta", sa.JSON(), nullable=False),
        _ts(),
        _ts("updated_at"),
    )
    op.create_table(
        "story_lines",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "story_id", sa.Uuid(), sa.ForeignKey("stories.id", ondelete="CASCADE"), nullable=False, index=True
        ),
        sa.Column("key", sa.String(40), nullable=False),
        sa.Column("scene_index", sa.Integer(), nullable=False),
        sa.Column("index", sa.Integer(), nullable=False),
        sa.Column("speaker", sa.String(40), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("emotion", sa.String(20), nullable=False),
        sa.Column("action", sa.String(30), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error", sa.Text()),
        sa.Column("cache_key", sa.String(64)),
        sa.Column("audio_key", sa.String(300)),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("env", sa.JSON(), nullable=False),
        sa.Column("cost_usd", sa.Float(), nullable=False),
    )
    op.create_table(
        "story_scenes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "story_id", sa.Uuid(), sa.ForeignKey("stories.id", ondelete="CASCADE"), nullable=False, index=True
        ),
        sa.Column("index", sa.Integer(), nullable=False),
        sa.Column("scene_json", sa.JSON(), nullable=False),
        sa.Column("errors", sa.JSON(), nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("audio_key", sa.String(300)),
        sa.Column("animatic_key", sa.String(300)),
        sa.Column("final_key", sa.String(300)),
        sa.Column("status", sa.String(16), nullable=False),
    )
    op.create_table(
        "story_tts_cache",
        sa.Column("cache_key", sa.String(64), primary_key=True),
        sa.Column("audio_key", sa.String(300), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("chars", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.Float(), nullable=False),
        _ts(),
    )


def downgrade() -> None:
    for t in (
        "story_tts_cache",
        "story_scenes",
        "story_lines",
        "stories",
        "story_locations",
        "story_characters",
    ):
        op.drop_table(t)
