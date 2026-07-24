"""add title/concept_anchor/brief/script to videos (idea_gen, script_gen)

Revision ID: 0004
Revises: 0003
Create Date: 2026-07-24

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("videos", sa.Column("title", sa.String(length=512), nullable=True))
    op.add_column("videos", sa.Column("concept_anchor", sa.String(length=255), nullable=True))
    op.add_column("videos", sa.Column("brief", sa.Text(), nullable=True))
    op.add_column("videos", sa.Column("script", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("videos", "script")
    op.drop_column("videos", "brief")
    op.drop_column("videos", "concept_anchor")
    op.drop_column("videos", "title")
