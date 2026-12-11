"""Distribution measurement (spec 0021)

Revision ID: 0037
Revises: 0036
Create Date: 2026-12-12

studio_exports / studio_video_stats: the YouTube Studio "Content" exports the owner uploads on
/scorecard (per-video impressions and click-through). scorecard_sends: each weekly scorecard and
the week-8 report that reached Telegram, with the payload the dashboard shows. New tables only:
master ignores them.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0037"
down_revision: Union[str, None] = "0036"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "studio_exports",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("channel_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("channels.id"), nullable=False),
        sa.Column("range_start", sa.Date(), nullable=False),
        sa.Column("range_end", sa.Date(), nullable=False),
        sa.Column("file_name", sa.String(255), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_studio_exports_channel_id", "studio_exports", ["channel_id"])
    op.create_table(
        "studio_video_stats",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("export_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("studio_exports.id"), nullable=False),
        sa.Column("youtube_video_id", sa.String(32), nullable=False),
        sa.Column("title", sa.String(512), nullable=False),
        sa.Column("published_on", sa.Date(), nullable=True),
        sa.Column("duration_s", sa.Integer(), nullable=True),
        sa.Column("views", sa.Integer(), nullable=True),
        sa.Column("impressions", sa.Integer(), nullable=True),
        sa.Column("ctr", sa.Float(), nullable=True),
        sa.Column("viewed_pct", sa.Float(), nullable=True),
    )
    op.create_index("ix_studio_video_stats_export_id", "studio_video_stats", ["export_id"])
    op.create_table(
        "scorecard_sends",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("week", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("delivered", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("sent_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("week", "kind", name="uq_scorecard_sends_week_kind"),
    )


def downgrade() -> None:
    op.drop_table("scorecard_sends")
    op.drop_index("ix_studio_video_stats_export_id", table_name="studio_video_stats")
    op.drop_table("studio_video_stats")
    op.drop_index("ix_studio_exports_channel_id", table_name="studio_exports")
    op.drop_table("studio_exports")
