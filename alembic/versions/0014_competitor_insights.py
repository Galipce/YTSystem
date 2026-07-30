"""add competitor_insights table (competitor_scout)

Revision ID: 0014
Revises: 0013
Create Date: 2026-07-30

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0014"
down_revision: Union[str, None] = "0013"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "competitor_insights",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("sub_niche", sa.String(128), nullable=False),
        sa.Column("youtube_video_id", sa.String(32), nullable=False),
        sa.Column("title", sa.String(512), nullable=False),
        sa.Column("channel_title", sa.String(255), nullable=True),
        sa.Column("view_count", sa.Integer(), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="found"),
        sa.Column("hook_type", sa.String(255), nullable=True),
        sa.Column("structural_pattern_summary", sa.Text(), nullable=True),
        sa.Column("structural_pattern_beats", sa.JSON(), nullable=True),
        sa.Column("pulse_score", sa.Float(), nullable=True),
        sa.Column("vidpulse_report_url", sa.String(512), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("analyzed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("youtube_video_id", name="uq_competitor_insights_video_id"),
    )


def downgrade() -> None:
    op.drop_table("competitor_insights")
