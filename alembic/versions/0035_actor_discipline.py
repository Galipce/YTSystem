"""Delta Ledger topic discipline (spec 0017)

Revision ID: 0035
Revises: 0034
Create Date: 2026-12-10

videos.sources: the script's distinct sources, one "publisher, document" line each (NULL =
written before deploy or on a channel without actor rules). published_videos.kind: "long" |
"short" from the import's tab (NULL = imported before deploy, counts as long-form until the
next import fills it). published_videos.main_actor / main_actor_mapped_by: the video's main
actor and who set it ("pipeline" | "auto" | "owner"; NULL = not mapped; mapped with actor NULL =
"no single actor"). All nullable: master ignores them.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0035"
down_revision: Union[str, None] = "0034"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("videos", sa.Column("sources", sa.JSON(), nullable=True))
    op.add_column("published_videos", sa.Column("kind", sa.String(8), nullable=True))
    op.add_column("published_videos", sa.Column("main_actor", sa.String(120), nullable=True))
    op.add_column("published_videos", sa.Column("main_actor_mapped_by", sa.String(16), nullable=True))


def downgrade() -> None:
    op.drop_column("published_videos", "main_actor_mapped_by")
    op.drop_column("published_videos", "main_actor")
    op.drop_column("published_videos", "kind")
    op.drop_column("videos", "sources")
