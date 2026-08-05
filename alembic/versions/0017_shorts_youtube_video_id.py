"""add shorts_youtube_video_id column to videos

Revision ID: 0017
Revises: 0016
Create Date: 2026-08-05

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0017"
down_revision: Union[str, None] = "0016"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("videos", sa.Column("shorts_youtube_video_id", sa.String(32), nullable=True))


def downgrade() -> None:
    op.drop_column("videos", "shorts_youtube_video_id")
