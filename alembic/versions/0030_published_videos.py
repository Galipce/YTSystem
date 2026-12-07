"""published_videos: a channel's already-published YouTube videos (spec 0007)

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-07

Imported history only - kept apart from `videos`, which every production
stage, review, upload and analytics job claims from by state, so an
imported video can never be picked up by any of them.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision: str = "0030"
down_revision: Union[str, None] = "0029"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "published_videos",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("channel_id", UUID(as_uuid=True), sa.ForeignKey("channels.id"), nullable=False, index=True),
        sa.Column("youtube_video_id", sa.String(32), nullable=False, unique=True),
        sa.Column("title", sa.String(512), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("imported_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("published_videos")
