"""initial schema: videos, state_transitions

Revision ID: 0001
Revises:
Create Date: 2026-07-24

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

VIDEO_STATES = (
    "IDEA",
    "SCRIPTED",
    "ORIGINALITY_PASSED",
    "ASSETS_READY",
    "ASSEMBLED",
    "METADATA_READY",
    "PENDING_REVIEW",
    "APPROVED",
    "UPLOADED",
    "PUBLISHED",
    "ANALYZED",
)


def upgrade() -> None:
    video_state = postgresql.ENUM(*VIDEO_STATES, name="video_state")
    video_state.create(op.get_bind(), checkfirst=True)

    op.create_table(
        "videos",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("channel", sa.String(length=255), nullable=False),
        sa.Column("niche", sa.String(length=255), nullable=False),
        sa.Column("state", postgresql.ENUM(*VIDEO_STATES, name="video_state", create_type=False), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "state_transitions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("video_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("videos.id"), nullable=False),
        sa.Column(
            "from_state", postgresql.ENUM(*VIDEO_STATES, name="video_state", create_type=False), nullable=True
        ),
        sa.Column("to_state", postgresql.ENUM(*VIDEO_STATES, name="video_state", create_type=False), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_state_transitions_video_id", "state_transitions", ["video_id"])


def downgrade() -> None:
    op.drop_index("ix_state_transitions_video_id", table_name="state_transitions")
    op.drop_table("state_transitions")
    op.drop_table("videos")
    postgresql.ENUM(name="video_state").drop(op.get_bind(), checkfirst=True)
