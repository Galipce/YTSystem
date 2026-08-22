"""add per-channel script length targets to channels

Revision ID: 0024
Revises: 0023
Create Date: 2026-08-22

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0024"
down_revision: Union[str, None] = "0023"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("channels", sa.Column("script_target_words_min", sa.Integer(), nullable=False, server_default="1300"))
    op.add_column("channels", sa.Column("script_target_words_max", sa.Integer(), nullable=False, server_default="1700"))
    op.add_column("channels", sa.Column("script_min_words_hard_floor", sa.Integer(), nullable=False, server_default="1034"))


def downgrade() -> None:
    op.drop_column("channels", "script_min_words_hard_floor")
    op.drop_column("channels", "script_target_words_max")
    op.drop_column("channels", "script_target_words_min")
