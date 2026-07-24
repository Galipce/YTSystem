"""widen trend_snapshots.keyword to unbounded text

Some Google Trends "rising" related queries are full sentences (200+
chars, e.g. quiz-style search phrases) and overflowed VARCHAR(255) in
production on first real run.

Revision ID: 0003
Revises: 0002
Create Date: 2026-07-24

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column("trend_snapshots", "keyword", type_=sa.Text(), existing_type=sa.String(length=255))


def downgrade() -> None:
    op.alter_column(
        "trend_snapshots", "keyword", type_=sa.String(length=255), existing_type=sa.Text()
    )
