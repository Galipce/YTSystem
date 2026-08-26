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
from difflib import SequenceMatcher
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

# Two titles at or above this ratio (difflib.SequenceMatcher, 0-1) are
# flagged as a template-risk pair - rough calibration: two genuinely
# distinct titles in this channel's own style ("Why You Double Down on
# a Failing Plan" vs "Why Your Brain Sounds the Alarm Before You Can
# Think") sit well under 0.4; a title that only swapped the topic noun
# in an otherwise-identical frame sits well over 0.6.
TITLE_SIMILARITY_THRESHOLD = 0.6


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


def _title_similarity_pairs(titles: list[tuple[str, str]]) -> list[dict]:
    """Pairwise lexical similarity across every (video_id, title) pair -
    the automated version of the diagnosis guide's manual "kalıp testi"
    (section 6.2: lay the last 10 titles side by side, would a stranger
    call these bot-made?). difflib.SequenceMatcher, not an embedding
    model: this is a template-repetition check, which cares about
    surface-level phrase reuse ("X Psychology: Why Y") more than
    semantic closeness, and it's stdlib-only - no new heavy ML
    dependency in the dashboard's own image for one diagnostic panel
    (services/originality_gate already carries sentence-transformers
    for its own, different job: scoring a new *script* against recent
    ones, not titles against each other)."""
    pairs = []
    for i in range(len(titles)):
        for j in range(i + 1, len(titles)):
            ratio = SequenceMatcher(None, titles[i][1], titles[j][1]).ratio()
            if ratio >= TITLE_SIMILARITY_THRESHOLD:
                pairs.append({"a": titles[i][1], "b": titles[j][1], "ratio": ratio})
    return sorted(pairs, key=lambda p: -p["ratio"])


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

        # Per-video table - every 7d row, not just the single best one,
        # so "why did THIS one do better" is answerable by scanning a
        # table instead of only ever seeing the single outlier charted.
        table_result = await session.execute(
            select(VideoAnalytics, Video.title)
            .join(Video, VideoAnalytics.video_id == Video.id)
            .where(Video.channel_id == channel.id, VideoAnalytics.window == "7d", VideoAnalytics.views.is_not(None))
            .order_by(VideoAnalytics.views.desc())
        )
        analytics_table = [
            {
                "title": title,
                "kind": va.kind,
                "views": va.views,
                "avg_pct": va.average_view_percentage,
                "avg_duration_s": va.average_view_duration_s,
            }
            for va, title in table_result.all()
        ]

        # Upload cadence - each Video row can carry TWO separate real
        # YouTube uploads (long-form + Shorts, via youtube_video_id /
        # shorts_youtube_video_id), but only one uploaded_at timestamp.
        # Counting one histogram entry per ROW undercounts against the
        # channel's real videoCount - found live 2026-08-26 comparing
        # this page's own two numbers against each other. Both IDs get
        # attributed to the same uploaded_at date (the only timestamp
        # actually stored), which is an approximation for the Shorts
        # side but keeps the total count honest.
        upload_result = await session.execute(
            select(Video.uploaded_at, Video.youtube_video_id, Video.shorts_youtube_video_id).where(
                Video.channel_id == channel.id, Video.uploaded_at.is_not(None)
            )
        )
        upload_dates: list[date] = []
        for uploaded_at, yt_id, shorts_yt_id in upload_result.all():
            d = uploaded_at.date()
            if yt_id:
                upload_dates.append(d)
            if shorts_yt_id:
                upload_dates.append(d)

        # Title-similarity ("kalıp testi") over every published title.
        title_result = await session.execute(
            select(Video.id, Video.title).where(Video.channel_id == channel.id, Video.title.is_not(None))
        )
        titles = [(str(vid), t) for vid, t in title_result.all()]

    long_views = views_by_kind.get("long", [])
    shorts_views = views_by_kind.get("shorts", [])
    similar_title_pairs = _title_similarity_pairs(titles)

    # Live channel stats - one cheap channels.list call (COST_CHANNELS_LIST
    # unit), same pattern services/quality_gate etc. already use via
    # shared/youtube_client.py. Never fatal: a stale/misconfigured token
    # shouldn't take the whole diagnosis page down, just that one panel.
    channel_stats = None
    channel_status = None
    client = None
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
    best_country = []
    best_duration_s = None
    best_dropoff_s = None
    if best is not None:
        best_analytics, best_video = best
        best_traffic = sorted(best_analytics.traffic_sources or [], key=lambda r: -r.get("views", 0))
        if best_analytics.retention_curve:
            best_curve_points = _retention_svg_points(best_analytics.retention_curve)

        best_yt_id = (
            best_video.youtube_video_id if best_analytics.kind == "long" else best_video.shorts_youtube_video_id
        )
        if client is not None and best_yt_id:
            try:
                durations = await client.get_video_durations([best_yt_id])
                best_duration_s = durations.get(best_yt_id)
                if best_duration_s and best_analytics.average_view_percentage is not None:
                    best_dropoff_s = round(best_duration_s * best_analytics.average_view_percentage / 100)
            except Exception as exc:
                logger.warning("channel_diagnosis: duration fetch failed for %s: %s", best_yt_id, exc)
            try:
                best_country = await client.get_video_country_views(best_yt_id, "2020-01-01", date.today().isoformat())
            except Exception as exc:
                logger.warning("channel_diagnosis: country breakdown failed for %s: %s", best_yt_id, exc)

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
            "best_country": best_country,
            "best_duration_s": best_duration_s,
            "best_dropoff_s": best_dropoff_s,
            "best_curve_points": best_curve_points,
            "analytics_table": analytics_table,
            "similar_title_pairs": similar_title_pairs,
            "title_similarity_threshold_pct": round(TITLE_SIMILARITY_THRESHOLD * 100),
            "chart_w": CHART_W + CHART_LEFT + 50,
            "chart_h": CHART_H + CHART_TOP + 60,
        },
    )
