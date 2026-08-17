"""add shorts_title and shorts_description columns to videos

Revision ID: 0020
Revises: 0019
Create Date: 2026-08-17

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0020"
down_revision: Union[str, None] = "0019"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("videos", sa.Column("shorts_title", sa.Text(), nullable=True))
    op.add_column("videos", sa.Column("shorts_description", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("videos", "shorts_description")
    op.drop_column("videos", "shorts_title")
