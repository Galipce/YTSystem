"""add assets_manifest/video_path/shorts_video_path to videos (asset_gen + assembler)

Revision ID: 0007
Revises: 0006
Create Date: 2026-07-24

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: Union[str, None] = "0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("videos", sa.Column("assets_manifest", sa.JSON(), nullable=True))
    op.add_column("videos", sa.Column("video_path", sa.Text(), nullable=True))
    op.add_column("videos", sa.Column("shorts_video_path", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("videos", "shorts_video_path")
    op.drop_column("videos", "video_path")
    op.drop_column("videos", "assets_manifest")
