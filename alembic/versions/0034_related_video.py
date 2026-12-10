"""Related video (spec 0015): whether the owner set YouTube's "Related video" on a Short

Revision ID: 0034
Revises: 0033
Create Date: 2026-12-10

videos.related_video NULL = a Short uploaded before deploy (or none): never listed, never
reminded; 'pending' at the Short's upload, 'reminded' once Telegram took the reminder, 'set'
when the owner marked it. Nullable: master ignores it.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0034"
down_revision: Union[str, None] = "0033"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("videos", sa.Column("related_video", sa.String(16), nullable=True))


def downgrade() -> None:
    op.drop_column("videos", "related_video")
