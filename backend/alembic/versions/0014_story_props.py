"""Story Studio: painted props (objects and non-speaking figures the narration names), drawn once per channel.

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-08
"""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "story_props",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("channel", sa.String(40), nullable=False, index=True),
        sa.Column("slug", sa.String(40), nullable=False),
        sa.Column("desc", sa.Text(), nullable=False),
        sa.Column("size", sa.Float(), nullable=False),
        sa.Column("shape", sa.String(10), nullable=False),
        sa.Column("art", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("channel", "slug", name="uq_story_props_channel_slug"),
    )


def downgrade() -> None:
    op.drop_table("story_props")
