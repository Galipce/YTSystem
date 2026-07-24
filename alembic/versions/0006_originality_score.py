"""add originality_score to videos (CLAUDE.md section 2 originality gate)

Revision ID: 0006
Revises: 0005
Create Date: 2026-07-24

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: Union[str, None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("videos", sa.Column("originality_score", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("videos", "originality_score")
