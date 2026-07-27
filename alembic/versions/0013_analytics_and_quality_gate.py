"""add analytics_collector/performance_analyzer/quality_gate tables+columns

Revision ID: 0013
Revises: 0012
Create Date: 2026-07-27

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0013"
down_revision: Union[str, None] = "0012"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("videos", sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("videos", sa.Column("vidpulse_score", sa.Float(), nullable=True))
    op.add_column("videos", sa.Column("vidpulse_report_url", sa.String(512), nullable=True))

    op.create_table(
        "video_analytics",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("video_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("videos.id"), nullable=False),
        sa.Column("window", sa.String(8), nullable=False),
        sa.Column("views", sa.Integer(), nullable=True),
        sa.Column("likes", sa.Integer(), nullable=True),
        sa.Column("comments", sa.Integer(), nullable=True),
        sa.Column("average_view_duration_s", sa.Float(), nullable=True),
        sa.Column("average_view_percentage", sa.Float(), nullable=True),
        sa.Column("subscribers_gained", sa.Integer(), nullable=True),
        sa.Column("impressions", sa.Integer(), nullable=True),
        sa.Column("impressions_ctr", sa.Float(), nullable=True),
        sa.Column("traffic_sources", sa.JSON(), nullable=True),
        sa.Column("retention_curve", sa.JSON(), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("video_id", "window", name="uq_video_analytics_video_window"),
    )

    op.create_table(
        "performance_lessons",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("video_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("videos.id"), nullable=False),
        sa.Column("classification", sa.String(32), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("reasoning", sa.Text(), nullable=False),
        sa.Column("suggested_action", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("performance_lessons")
    op.drop_table("video_analytics")
    op.drop_column("videos", "vidpulse_report_url")
    op.drop_column("videos", "vidpulse_score")
    op.drop_column("videos", "uploaded_at")
