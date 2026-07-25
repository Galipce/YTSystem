"""add sub_niche (idea_gen long-tail targeting) and thumbnail_path (thumbnail_gen)

Revision ID: 0008
Revises: 0007
Create Date: 2026-07-26

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: Union[str, None] = "0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("videos", sa.Column("sub_niche", sa.String(128), nullable=True))
    op.add_column("videos", sa.Column("thumbnail_path", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("videos", "thumbnail_path")
    op.drop_column("videos", "sub_niche")
