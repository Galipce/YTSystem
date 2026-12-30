"""videos.fact_check: the result of the fact check (spec 0030)

Revision ID: 0041
Revises: 0040
Create Date: 2026-12-31

NULL = made before the check existed. A video in ORIGINALITY_PASSED without narration at the deploy
is checked like a new one (shared/fact_check.py, check_due).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0041"
down_revision: Union[str, None] = "0040"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("videos", sa.Column("fact_check", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("videos", "fact_check")
