"""llm_spend_months: monthly Anthropic spend ledger (spec 0002)

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-07

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0028"
down_revision: Union[str, None] = "0027"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "llm_spend_months",
        sa.Column("month", sa.String(7), primary_key=True),
        sa.Column("total_usd", sa.Numeric(12, 6), nullable=False, server_default="0"),
        sa.Column("alert_70_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("alert_cap_sent_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("llm_spend_months")
