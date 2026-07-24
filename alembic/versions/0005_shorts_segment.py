"""add shorts_segment to videos (long-form primary + Shorts repurposing)

Revision ID: 0005
Revises: 0004
Create Date: 2026-07-24

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("videos", sa.Column("shorts_segment", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("videos", "shorts_segment")
