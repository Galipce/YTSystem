"""make videos.channel_id NOT NULL

Revision ID: 0023
Revises: 0022
Create Date: 2026-08-22

Operational dependency: run `python -m scripts.bootstrap_channels` after
0022 and before this migration - it backfills channel_id on every existing
video. Running this migration first will fail on any row still NULL.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0023"
down_revision: Union[str, None] = "0022"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column("videos", "channel_id", nullable=False)


def downgrade() -> None:
    op.alter_column("videos", "channel_id", nullable=True)
