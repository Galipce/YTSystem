"""add metadata_gen fields: titles/description/tags/chapters, synthetic-media flag

Revision ID: 0009
Revises: 0008
Create Date: 2026-07-26

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: Union[str, None] = "0008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("videos", sa.Column("metadata_titles", sa.JSON(), nullable=True))
    op.add_column("videos", sa.Column("metadata_description", sa.Text(), nullable=True))
    op.add_column("videos", sa.Column("metadata_tags", sa.JSON(), nullable=True))
    op.add_column("videos", sa.Column("metadata_chapters", sa.JSON(), nullable=True))
    op.add_column("videos", sa.Column("contains_synthetic_media", sa.Boolean(), nullable=True))


def downgrade() -> None:
    op.drop_column("videos", "contains_synthetic_media")
    op.drop_column("videos", "metadata_chapters")
    op.drop_column("videos", "metadata_tags")
    op.drop_column("videos", "metadata_description")
    op.drop_column("videos", "metadata_titles")
