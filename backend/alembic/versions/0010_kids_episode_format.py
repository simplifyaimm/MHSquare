"""Kids episode format: "story" (default) or "habits" (Good Habit vs Bad Habit split-screen).

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-02
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("kids_episodes", sa.Column("format", sa.String(16), nullable=False, server_default="story"))


def downgrade() -> None:
    op.drop_column("kids_episodes", "format")
