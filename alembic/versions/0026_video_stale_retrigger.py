"""add stale_retrigger_count / stale_retrigger_state to videos

Revision ID: 0026
Revises: 0025
Create Date: 2026-08-23

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0026"
down_revision: Union[str, None] = "0025"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "videos", sa.Column("stale_retrigger_count", sa.Integer(), nullable=False, server_default="0")
    )
    op.add_column(
        "videos",
        sa.Column("stale_retrigger_state", sa.Enum(name="video_state", create_type=False), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("videos", "stale_retrigger_state")
    op.drop_column("videos", "stale_retrigger_count")
