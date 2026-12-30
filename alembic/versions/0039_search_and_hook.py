"""Search-first topics, number-first opening, audio language, channel hygiene (spec 0024)

Revision ID: 0039
Revises: 0038
Create Date: 2026-12-16

videos.search_term / search_demand: the term an idea targets and whether YouTube's suggestions
showed it (NULL = made before 0024: the old title rules apply). measurement_windows: the restart
of the spec 0021 window - this migration runs at deploy, so it records the deploy day
(Europe/Istanbul) and the window starts on the first Monday after it (plan R-3).
scorecard_sends.window_start: sends are keyed by window (existing rows = 2026-12-14).
sub_niche_playlists / channel_change_proposals: the owner-approved playlist and keyword changes.
"""
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Sequence, Union
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0039"
down_revision: Union[str, None] = "0038"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

REASON = (
    "spec 0024 changed the format (search-first topics and titles, a number-first opening, "
    "declared audio language); the owner restarted the window on 2026-12-16"
)


def _restart_start(deploy_day: date) -> date:
    # the first Monday strictly after the deploy day - same rule as shared.measurement.restart_start
    return deploy_day + timedelta(days=7 - deploy_day.weekday())


def upgrade() -> None:
    op.add_column("videos", sa.Column("search_term", sa.String(120), nullable=True))
    op.add_column("videos", sa.Column("search_demand", sa.String(16), nullable=True))

    windows = op.create_table(
        "measurement_windows",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("start", sa.Date(), nullable=False, unique=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("recorded_on", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    deploy_day = datetime.now(timezone.utc).astimezone(ZoneInfo("Europe/Istanbul")).date()
    op.bulk_insert(windows, [{"id": uuid.uuid4(), "start": _restart_start(deploy_day), "reason": REASON,
                              "recorded_on": deploy_day}])

    op.add_column("scorecard_sends", sa.Column("window_start", sa.Date(), nullable=False,
                                               server_default="2026-12-14"))
    op.drop_constraint("uq_scorecard_sends_week_kind", "scorecard_sends", type_="unique")
    op.create_unique_constraint("uq_scorecard_sends_window_week_kind", "scorecard_sends",
                                ["window_start", "week", "kind"])

    op.create_table(
        "sub_niche_playlists",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("channel_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("channels.id"), nullable=False),
        sa.Column("sub_niche", sa.String(128), nullable=False),
        sa.Column("playlist_id", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("channel_id", "sub_niche", name="uq_sub_niche_playlists_channel_sub_niche"),
    )
    op.create_index("ix_sub_niche_playlists_channel_id", "sub_niche_playlists", ["channel_id"])
    op.create_table(
        "channel_change_proposals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("channel_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("channels.id"), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="waiting"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_channel_change_proposals_channel_id", "channel_change_proposals", ["channel_id"])


def downgrade() -> None:
    op.drop_index("ix_channel_change_proposals_channel_id", table_name="channel_change_proposals")
    op.drop_table("channel_change_proposals")
    op.drop_index("ix_sub_niche_playlists_channel_id", table_name="sub_niche_playlists")
    op.drop_table("sub_niche_playlists")
    op.drop_constraint("uq_scorecard_sends_window_week_kind", "scorecard_sends", type_="unique")
    op.execute("DELETE FROM scorecard_sends WHERE window_start <> '2026-12-14'")
    op.create_unique_constraint("uq_scorecard_sends_week_kind", "scorecard_sends", ["week", "kind"])
    op.drop_column("scorecard_sends", "window_start")
    op.drop_table("measurement_windows")
    op.drop_column("videos", "search_demand")
    op.drop_column("videos", "search_term")
