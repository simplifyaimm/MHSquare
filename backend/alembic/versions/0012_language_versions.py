"""Language versions: a Hinglish project is linked to the English project whose shots it re-times.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-05
"""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("language", sa.String(16), nullable=False, server_default="en"))
    op.add_column("projects", sa.Column("source_project_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_projects_source", "projects", "projects", ["source_project_id"], ["id"],
                          ondelete="SET NULL")  # fmt: skip
    op.create_index("ix_projects_source_project_id", "projects", ["source_project_id"])


def downgrade() -> None:
    op.drop_index("ix_projects_source_project_id", "projects")
    op.drop_constraint("fk_projects_source", "projects", type_="foreignkey")
    op.drop_column("projects", "source_project_id")
    op.drop_column("projects", "language")
