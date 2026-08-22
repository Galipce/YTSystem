"""add scheduled_publish_at / shorts_scheduled_publish_at to videos

Revision ID: 0025
Revises: 0024
Create Date: 2026-08-23

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0025"
down_revision: Union[str, None] = "0024"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("videos", sa.Column("scheduled_publish_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("videos", sa.Column("shorts_scheduled_publish_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("videos", "shorts_scheduled_publish_at")
    op.drop_column("videos", "scheduled_publish_at")
