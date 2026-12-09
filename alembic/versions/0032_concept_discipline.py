"""Topic discipline (spec 0013): published videos' concept mapping, the idea wait and the
running-low alert day

Revision ID: 0032
Revises: 0031
Create Date: 2026-12-09

published_videos.concept_mapped_by NULL = not mapped yet; mapped with concept NULL = "no
listed concept". channels.idea_refused_until / concept_low_alert_on live in Postgres because
redis has no volume.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0032"
down_revision: Union[str, None] = "0031"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("published_videos", sa.Column("concept", sa.String(255), nullable=True))
    op.add_column("published_videos", sa.Column("concept_mapped_by", sa.String(16), nullable=True))
    op.add_column("channels", sa.Column("idea_refused_until", sa.DateTime(timezone=True), nullable=True))
    op.add_column("channels", sa.Column("concept_low_alert_on", sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column("channels", "concept_low_alert_on")
    op.drop_column("channels", "idea_refused_until")
    op.drop_column("published_videos", "concept_mapped_by")
    op.drop_column("published_videos", "concept")
