"""Strong thumbnails (spec 0023)

Revision ID: 0038
Revises: 0037
Create Date: 2026-12-14

videos.thumbnail_concept / thumbnail_variants / thumbnail_selected: the thumbnail idea born with
the video idea, the three rendered variants, and the owner's pick at review. All nullable: a
video made before the deploy keeps NULLs and its one thumbnail_path (requirement 10).
image_spend_months: the monthly image-model ledger (shared/image_spend.py, US$10 cap).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0038"
down_revision: Union[str, None] = "0037"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("videos", sa.Column("thumbnail_concept", sa.JSON(), nullable=True))
    op.add_column("videos", sa.Column("thumbnail_variants", sa.JSON(), nullable=True))
    op.add_column("videos", sa.Column("thumbnail_selected", sa.Integer(), nullable=True))
    op.create_table(
        "image_spend_months",
        sa.Column("month", sa.String(7), primary_key=True),
        sa.Column("total_usd", sa.Numeric(12, 6), nullable=False, server_default="0"),
        sa.Column("alert_70_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cap_alert_day", sa.String(10), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("image_spend_months")
    op.drop_column("videos", "thumbnail_selected")
    op.drop_column("videos", "thumbnail_variants")
    op.drop_column("videos", "thumbnail_concept")
