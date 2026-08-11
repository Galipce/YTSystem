"""add kind column to video_analytics (long vs shorts analytics rows)

Revision ID: 0018
Revises: 0017
Create Date: 2026-08-11

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0018"
down_revision: Union[str, None] = "0017"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "video_analytics",
        sa.Column("kind", sa.String(8), nullable=False, server_default="long"),
    )
    op.drop_constraint("uq_video_analytics_video_window", "video_analytics", type_="unique")
    op.create_unique_constraint(
        "uq_video_analytics_video_window_kind", "video_analytics", ["video_id", "window", "kind"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_video_analytics_video_window_kind", "video_analytics", type_="unique")
    op.create_unique_constraint(
        "uq_video_analytics_video_window", "video_analytics", ["video_id", "window"]
    )
    op.drop_column("video_analytics", "kind")
