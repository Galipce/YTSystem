"""add channels table and videos.channel_id

Revision ID: 0022
Revises: 0021
Create Date: 2026-08-22

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0022"
down_revision: Union[str, None] = "0021"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "channels",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("slug", sa.String(64), nullable=False, unique=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("niche", sa.String(255), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("youtube_channel_id", sa.String(32), nullable=True),
        sa.Column("youtube_handle", sa.String(64), nullable=True),
        sa.Column("youtube_client_id", sa.String(255), nullable=True),
        sa.Column("youtube_client_secret", sa.String(255), nullable=True),
        sa.Column("youtube_refresh_token", sa.Text(), nullable=True),
        sa.Column("youtube_proxy_url", sa.String(512), nullable=True),
        sa.Column("youtube_daily_quota_units", sa.Integer(), nullable=False, server_default="10000"),
        sa.Column("youtube_playlist_id_all_episodes", sa.String(64), nullable=True),
        sa.Column("youtube_category_id", sa.String(8), nullable=False, server_default="27"),
        sa.Column("tts_voice_id", sa.String(64), nullable=True),
        sa.Column("thumbnail_accent_color", sa.String(7), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.add_column(
        "videos",
        sa.Column("channel_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("channels.id"), nullable=True),
    )
    op.create_index("ix_videos_channel_id", "videos", ["channel_id"])


def downgrade() -> None:
    op.drop_index("ix_videos_channel_id", table_name="videos")
    op.drop_column("videos", "channel_id")
    op.drop_table("channels")
