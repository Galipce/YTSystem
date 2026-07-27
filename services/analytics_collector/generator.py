"""Pulls real YouTube Analytics data for uploaded videos at the +48h and
+7d marks (CLAUDE.md section 6). Windows are anchored to `Video.uploaded_at`
(set by uploader); each due window is fetched once - the
uq_video_analytics_video_window constraint plus an on_conflict_do_nothing
keeps re-runs idempotent even if the scheduler fires twice on the same day.
"""

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from shared.db import get_session
from shared.models import Video, VideoAnalytics, VideoState
from shared.youtube_client import YouTubeClient

WINDOWS = {
    "48h": timedelta(hours=48),
    "7d": timedelta(days=7),
}


def _due_windows(video: Video, already_collected: set[str]) -> list[str]:
    now = datetime.now(timezone.utc)
    return [
        window
        for window, delta in WINDOWS.items()
        if window not in already_collected and now >= video.uploaded_at + delta
    ]


def _to_int(value) -> int | None:
    return int(value) if value is not None else None


def _to_float(value) -> float | None:
    return float(value) if value is not None else None


async def run_analytics_collector() -> int:
    client = YouTubeClient()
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

    for video in videos:
        async with get_session() as session:
            existing = await session.execute(
                select(VideoAnalytics.window).where(VideoAnalytics.video_id == video.id)
            )
            already_collected = {row[0] for row in existing.all()}

        due = _due_windows(video, already_collected)
        if not due:
            continue

        start_date = video.uploaded_at.date().isoformat()
        end_date = datetime.now(timezone.utc).date().isoformat()

        for window in due:
            data = await client.get_video_analytics(video.youtube_video_id, start_date, end_date)
            async with get_session() as session:
                stmt = (
                    pg_insert(VideoAnalytics)
                    .values(
                        id=uuid.uuid4(),
                        video_id=video.id,
                        window=window,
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
                    .on_conflict_do_nothing(index_elements=["video_id", "window"])
                )
                await session.execute(stmt)
                await session.commit()
            collected += 1

    return collected
