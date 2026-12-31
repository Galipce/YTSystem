"""Pulls real YouTube Analytics data for uploaded videos at the +48h and
+7d marks (CLAUDE.md section 6), for both the long-form video and (when
present) its separate Shorts upload (`kind` distinguishes the two rows
per window). Windows count from the moment each cut goes public - its own
publish slot, or the upload when it has none: a video waits for its slot
for days, and counted from the upload most rows were stored at 0 views
before it was public (found live 2026-12-25) - each due window is fetched once, the
uq_video_analytics_video_window_kind constraint plus an
on_conflict_do_nothing keeps re-runs idempotent even if the scheduler
fires twice on the same day.
"""

import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from shared.db import get_channel, get_session
from shared.models import Video, VideoAnalytics, VideoState
from shared.youtube_client import YouTubeClient

WINDOWS = {
    "48h": timedelta(hours=48),
    "7d": timedelta(days=7),
}

# YouTube Analytics counts days in Pacific time; an evening slot is already the next day in UTC.
_ANALYTICS_DAY = ZoneInfo("America/Los_Angeles")


def _public_since(video: Video, kind: str) -> datetime:
    slot = video.shorts_scheduled_publish_at if kind == "shorts" else video.scheduled_publish_at
    return slot or video.uploaded_at


def _due_windows(video: Video, already_collected: set[str], kind: str = "long") -> list[str]:
    now = datetime.now(timezone.utc)
    return [
        window
        for window, delta in WINDOWS.items()
        if window not in already_collected and now >= _public_since(video, kind) + delta
    ]


def _to_int(value) -> int | None:
    return int(value) if value is not None else None


def _to_float(value) -> float | None:
    return float(value) if value is not None else None


async def _collect_for(client: YouTubeClient, video: Video, youtube_video_id: str, kind: str) -> int:
    async with get_session() as session:
        existing = await session.execute(
            select(VideoAnalytics.window).where(
                VideoAnalytics.video_id == video.id, VideoAnalytics.kind == kind
            )
        )
        already_collected = {row[0] for row in existing.all()}

    due = _due_windows(video, already_collected, kind)
    if not due:
        return 0

    start_date = _public_since(video, kind).astimezone(_ANALYTICS_DAY).date().isoformat()
    end_date = datetime.now(timezone.utc).date().isoformat()

    collected = 0
    for window in due:
        data = await client.get_video_analytics(youtube_video_id, start_date, end_date)
        async with get_session() as session:
            stmt = (
                pg_insert(VideoAnalytics)
                .values(
                    id=uuid.uuid4(),
                    video_id=video.id,
                    window=window,
                    kind=kind,
                    views=_to_int(data.get("views")),
                    likes=_to_int(data.get("likes")),
                    comments=_to_int(data.get("comments")),
                    average_view_duration_s=_to_float(data.get("averageViewDuration")),
                    average_view_percentage=_to_float(data.get("averageViewPercentage")),
                    subscribers_gained=_to_int(data.get("subscribersGained")),
                    impressions=_to_int(data.get("impressions")),
                    impressions_ctr=_to_float(data.get("impressionsClickThroughRate")),
                    traffic_sources=data.get("traffic_sources") or [],
                    retention_curve=data.get("retention_curve") or [],
                )
                .on_conflict_do_nothing(index_elements=["video_id", "window", "kind"])
            )
            await session.execute(stmt)
            await session.commit()
        collected += 1
    return collected


async def run_analytics_collector() -> int:
    collected = 0

    async with get_session() as session:
        result = await session.execute(
            select(Video).where(
                Video.state.in_([VideoState.UPLOADED, VideoState.PUBLISHED]),
                Video.uploaded_at.is_not(None),
                Video.youtube_video_id.is_not(None),
            )
        )
        videos = list(result.scalars().all())

    # One client per distinct channel, not one shared client for every
    # video - found live 2026-08-22: the Analytics API's ids=channel==MINE
    # filter means "whichever channel this OAuth token belongs to", so
    # using channel A's token against channel B's video would have
    # silently returned wrong-channel/empty data, not an error.
    clients: dict[uuid.UUID, YouTubeClient] = {}
    async with get_session() as session:
        for video in videos:
            if video.channel_id not in clients:
                channel = await get_channel(session, video.channel_id)
                clients[video.channel_id] = YouTubeClient(channel)
            client = clients[video.channel_id]
            collected += await _collect_for(client, video, video.youtube_video_id, "long")
            if video.shorts_youtube_video_id:
                collected += await _collect_for(client, video, video.shorts_youtube_video_id, "shorts")

    return collected
