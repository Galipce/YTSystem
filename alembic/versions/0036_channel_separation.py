"""Channel separation (spec 0019)

Revision ID: 0036
Revises: 0035
Create Date: 2026-12-11

videos.script_structure: the id of the episode structure (config/channels/<slug>/structures.yaml)
the script was written to (NULL = written before deploy). videos.owner_note: the owner's note,
added to the long-form description above the sources (NULL = none). Both nullable: master
ignores them.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0036"
down_revision: Union[str, None] = "0035"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("videos", sa.Column("script_structure", sa.String(40), nullable=True))
    op.add_column("videos", sa.Column("owner_note", sa.String(200), nullable=True))


def downgrade() -> None:
    op.drop_column("videos", "owner_note")
    op.drop_column("videos", "script_structure")
