"""intelligence tables: trend_snapshots, policy_updates, niche_scores

Revision ID: 0002
Revises: 0001
Create Date: 2026-07-24

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "trend_snapshots",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("geo", sa.String(length=8), nullable=False),
        sa.Column("category", sa.String(length=128), nullable=True),
        sa.Column("keyword", sa.String(length=255), nullable=False),
        sa.Column("metric_type", sa.String(length=32), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("collected_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_trend_snapshots_collected_at", "trend_snapshots", ["collected_at"])

    op.create_table(
        "policy_updates",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column("url", sa.String(length=1024), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("url", name="uq_policy_updates_url"),
    )

    op.create_table(
        "niche_scores",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("niche", sa.String(length=128), nullable=False),
        sa.Column("geo", sa.String(length=8), nullable=False),
        sa.Column("demand_score", sa.Float(), nullable=False),
        sa.Column("competition_score", sa.Float(), nullable=False),
        sa.Column("rpm_score", sa.Float(), nullable=False),
        sa.Column("producibility_score", sa.Float(), nullable=False),
        sa.Column("policy_risk_score", sa.Float(), nullable=False),
        sa.Column("multilingual_score", sa.Float(), nullable=False),
        sa.Column("total_score", sa.Float(), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_niche_scores_computed_at", "niche_scores", ["computed_at"])


def downgrade() -> None:
    op.drop_index("ix_niche_scores_computed_at", table_name="niche_scores")
    op.drop_table("niche_scores")
    op.drop_table("policy_updates")
    op.drop_index("ix_trend_snapshots_collected_at", table_name="trend_snapshots")
    op.drop_table("trend_snapshots")
