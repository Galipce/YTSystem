"""llm_usage_days + llm_pauses: subscription-path allowance and pause (spec 0003)

Revision ID: 0029
Revises: 0028
Create Date: 2026-12-07

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0029"
down_revision: Union[str, None] = "0028"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "llm_usage_days",
        sa.Column("day", sa.String(10), primary_key=True),
        sa.Column("requests", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("alert_80_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("alert_cap_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("alert_80_cap", sa.Integer(), nullable=True),
        sa.Column("alert_cap_cap", sa.Integer(), nullable=True),
    )
    op.create_table(
        "llm_pauses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.String(300), nullable=False),
        sa.Column("alert_sent_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("llm_pauses")
    op.drop_table("llm_usage_days")
