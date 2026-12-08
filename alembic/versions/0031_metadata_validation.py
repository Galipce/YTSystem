"""videos.metadata_validation: the metadata check's result (spec 0008)

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-08

{"status": "passed" | "warnings" | "blocked", "hard": [...], "warnings": [...],
"checked_at": ...}; NULL = made before spec 0008, "not validated".
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0031"
down_revision: Union[str, None] = "0030"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("videos", sa.Column("metadata_validation", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("videos", "metadata_validation")
