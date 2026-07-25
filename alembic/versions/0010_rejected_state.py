"""add REJECTED to video_state enum (human review gate outcome)

Revision ID: 0010
Revises: 0009
Create Date: 2026-07-26

"""
from typing import Sequence, Union

from alembic import op

revision: str = "0010"
down_revision: Union[str, None] = "0009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ALTER TYPE ... ADD VALUE can't run inside the transaction alembic
    # normally wraps migrations in - commit first so it runs standalone.
    op.execute("COMMIT")
    op.execute("ALTER TYPE video_state ADD VALUE IF NOT EXISTS 'REJECTED'")


def downgrade() -> None:
    # Postgres has no ALTER TYPE ... DROP VALUE - removing an enum value
    # requires rebuilding the type, not attempted here (no data loss risk
    # from leaving an unused enum value in place).
    pass
