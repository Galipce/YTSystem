"""add stock/AI ratio, edit coherence, and unique_angle columns to videos

Revision ID: 0015
Revises: 0014
Create Date: 2026-08-04

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0015"
down_revision: Union[str, None] = "0014"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("videos", sa.Column("unique_angle", sa.Text(), nullable=True))
    op.add_column("videos", sa.Column("ai_visual_ratio", sa.Float(), nullable=True))
    op.add_column("videos", sa.Column("edit_coherence_passed", sa.Boolean(), nullable=True))


def downgrade() -> None:
    op.drop_column("videos", "edit_coherence_passed")
    op.drop_column("videos", "ai_visual_ratio")
    op.drop_column("videos", "unique_angle")
