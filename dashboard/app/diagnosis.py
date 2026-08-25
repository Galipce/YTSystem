"""Kanal teşhis sayfası - ".claude/agents/youtube-kanal-teshis-rehberi.md"
rehberinin canlı veriyle çalışan hâli (2026-08-26 kararı: rehber tek
seferlik bir rapor değil, her kanal için tekrar çalıştırılabilir bir
teşhis aracı olmalı).

Rehberin "önce gösterime bak" adımı burada kasıtlı olarak eksik:
YouTube Analytics API'nin genel (public) sürümü `impressions` /
`impressionsClickThroughRate` metriklerini desteklemiyor (canlı
doğrulandı - "Unknown identifier (impressions)" hatasıyla döner, bu
otomasyonun hatası değil, API'nin kendi kısıtı). O yüzden sayfa bunu
açıkça bir kör nokta olarak işaretliyor, sessizce atlamıyor.
"""

import logging
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select

from shared.db import get_session
from shared.models import Channel, Video, VideoAnalytics
from shared.youtube_client import YouTubeClient

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=BASE_DIR / "templates")
router = APIRouter()

# Retention-curve SVG plot area, shared by every render so the chart's
# own math (see _retention_svg_points) only has to be written once.
CHART_LEFT, CHART_TOP = 50, 20
CHART_W, CHART_H = 930, 300


def _retention_svg_points(curve: list[dict]) -> str:
    """Maps a VidPulse-analytics-style retention curve
    ([{elapsedVideoTimeRatio, audienceWatchRatio}, ...]) onto the fixed
    chart viewBox - x = elapsed fraction, y = inverted watch ratio (higher
    retention draws higher up), matching the hand-plotted chart this page
    replaces."""
    points = []
    for row in curve:
        t = row.get("elapsedVideoTimeRatio", 0.0)
        r = row.get("audienceWatchRatio", 0.0)
        x = CHART_LEFT + t * CHART_W
        y = CHART_TOP + (1 - min(r, 1.0)) * CHART_H
        points.append(f"{x:.1f},{y:.1f}")
    return " ".join(points)


async def _best_video_analytics(session, channel_id) -> tuple[VideoAnalytics, Video] | None:
    """Picks the single most-watched (video, kind) pair in the last 7
    days - the one real data point worth charting in detail, same logic
    used to find "Psychology of Heartbreak" by hand for the first version
    of this page."""
    result = await session.execute(
        select(VideoAnalytics, Video)
        .join(Video, VideoAnalytics.video_id == Video.id)
        .where(
            Video.channel_id == channel_id,
            VideoAnalytics.window == "7d",
            VideoAnalytics.views.is_not(None),
        )
        .order_by(VideoAnalytics.views.desc())
    )
    row = result.first()
    return row


@router.get("/channels/{slug}/diagnosis", response_class=HTMLResponse)
async def channel_diagnosis(request: Request, slug: str):
    async with get_session() as session:
        channel = (await session.execute(select(Channel).where(Channel.slug == slug))).scalar_one_or_none()
        if channel is None:
            return HTMLResponse(f"Channel '{slug}' not found", status_code=404)

        # views-by-kind rollup, last 7 days
        kind_result = await session.execute(
            select(VideoAnalytics.kind, VideoAnalytics.views)
            .join(Video, VideoAnalytics.video_id == Video.id)
            .where(Video.channel_id == channel.id, VideoAnalytics.window == "7d", VideoAnalytics.views.is_not(None))
        )
        views_by_kind: dict[str, list[int]] = defaultdict(list)
        for kind, views in kind_result.all():
            views_by_kind[kind].append(views)

        best = await _best_video_analytics(session, channel.id)

        upload_result = await session.execute(
            select(Video.uploaded_at).where(Video.channel_id == channel.id, Video.uploaded_at.is_not(None))
        )
        upload_dates = [row[0].date() for row in upload_result.all()]

    long_views = views_by_kind.get("long", [])
    shorts_views = views_by_kind.get("shorts", [])

    # Live channel stats - one cheap channels.list call (COST_CHANNELS_LIST
    # unit), same pattern services/quality_gate etc. already use via
    # shared/youtube_client.py. Never fatal: a stale/misconfigured token
    # shouldn't take the whole diagnosis page down, just that one panel.
    channel_stats = None
    channel_status = None
    try:
        client = YouTubeClient(channel)
        yt_channel_id = channel.youtube_channel_id or await client.get_my_channel_id()
        stats_rows = await client.get_channel_stats([yt_channel_id])
        if stats_rows:
            channel_stats = stats_rows[0].get("statistics")
        channel_status = await client.get_my_channel_status()
    except Exception as exc:
        logger.warning("channel_diagnosis: live channel stats/status fetch failed for %s: %s", slug, exc)

    days_live = (date.today() - min(upload_dates)).days if upload_dates else None

    upload_histogram = sorted(Counter(upload_dates).items())

    best_curve_points = None
    best_video = None
    best_analytics = None
    best_traffic = []
    if best is not None:
        best_analytics, best_video = best
        best_traffic = sorted(best_analytics.traffic_sources or [], key=lambda r: -r.get("views", 0))
        if best_analytics.retention_curve:
            best_curve_points = _retention_svg_points(best_analytics.retention_curve)

    return templates.TemplateResponse(
        request,
        "diagnosis.html",
        {
            "channel": channel,
            "channel_stats": channel_stats,
            "channel_status": channel_status,
            "long_views_count": len(long_views),
            "long_views_total": sum(long_views),
            "shorts_views_count": len(shorts_views),
            "shorts_views_total": sum(shorts_views),
            "days_live": days_live,
            "upload_histogram": upload_histogram,
            "best_video": best_video,
            "best_analytics": best_analytics,
            "best_traffic": best_traffic,
            "best_curve_points": best_curve_points,
            "chart_w": CHART_W + CHART_LEFT + 50,
            "chart_h": CHART_H + CHART_TOP + 60,
        },
    )
