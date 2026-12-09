"""Format rules (spec 0014): the mark on scripts written under them, Delta Ledger's main
actor, the assembled video's narrated length

Revision ID: 0033
Revises: 0032
Create Date: 2026-12-10

videos.format_rules NULL = written before deploy, never checked. All nullable: master
ignores them.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0033"
down_revision: Union[str, None] = "0032"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("videos", sa.Column("format_rules", sa.String(16), nullable=True))
    op.add_column("videos", sa.Column("main_actor", sa.String(120), nullable=True))
    op.add_column("videos", sa.Column("narrated_seconds", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("videos", "narrated_seconds")
    op.drop_column("videos", "main_actor")
    op.drop_column("videos", "format_rules")
