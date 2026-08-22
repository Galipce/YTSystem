"""Finds real, high-performing videos in this channel's niche and learns
their STRUCTURAL pattern (hook type, beat/pacing outline, Pulse Score)
via VidPulse - deliberately never the transcript, wording, or specific
examples. CLAUDE.md section 2 forbids reusing another creator's
material; the point here is "this shape of hook/pacing works in this
niche," never anything a viewer or a policy reviewer could recognize as
copied. idea_gen reads recent rows as an additional signal, alongside
its own trend/policy/performance context.

Two-phase, one candidate at a time (mirrors originality_gate/quality_gate's
pick-one-and-go pattern):
  1. Discovery (fast): search YouTube for a real >=1M-view, last-90-day
     video not already scouted, insert it with status="found".
  2. Analysis (slow, 30-90 min): submit the oldest "found" row to
     VidPulse, extract only hook_type/structural_pattern/pulse_score.
Each run does at most one of these - discovery only when nothing is
pending analysis, so the daily search.list quota cost stays at one call.
"""

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml
from sqlalchemy import func, select

from shared.db import get_channel, get_session
from shared.models import CompetitorInsight
from shared.vidpulse_client import VidPulseClient
from shared.youtube_client import YouTubeClient

ROOT = Path(__file__).resolve().parents[2]

MIN_VIEW_COUNT = 1_000_000
LOOKBACK_DAYS = 90
SEARCH_MAX_RESULTS = 10


def _sub_niches_path(slug: str) -> Path:
    return ROOT / "config" / "channels" / slug / "sub_niches.yaml"


def _sub_niches(slug: str) -> list[dict]:
    doc = yaml.safe_load(_sub_niches_path(slug).read_text(encoding="utf-8"))
    return doc["sub_niches"]


async def _least_recently_scouted_sub_niche(slug: str) -> dict:
    sub_niches = _sub_niches(slug)
    async with get_session() as session:
        result = await session.execute(
            select(CompetitorInsight.sub_niche, func.max(CompetitorInsight.collected_at)).group_by(
                CompetitorInsight.sub_niche
            )
        )
        last_scouted = dict(result.all())

    epoch = datetime.min.replace(tzinfo=timezone.utc)
    sub_niches.sort(key=lambda sn: last_scouted.get(sn["name"]) or epoch)
    return sub_niches[0]


async def _discover_candidate(channel_id: uuid.UUID) -> CompetitorInsight | None:
    async with get_session() as session:
        channel = await get_channel(session, channel_id)
    sub_niche = await _least_recently_scouted_sub_niche(channel.slug)
    query = " ".join(sub_niche["keywords"][:2])
    published_after = (datetime.now(timezone.utc) - timedelta(days=LOOKBACK_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")

    client = YouTubeClient(channel)
    results = await client.search_videos(
        query, max_results=SEARCH_MAX_RESULTS, order="viewCount", published_after=published_after
    )
    snippets_by_id = {r["id"]["videoId"]: r["snippet"] for r in results if r.get("id", {}).get("videoId")}
    video_ids = list(snippets_by_id.keys())
    if not video_ids:
        return None

    stats = await client.get_video_stats(video_ids)
    views_by_id = {s["id"]: int(s.get("statistics", {}).get("viewCount", 0)) for s in stats}

    async with get_session() as session:
        existing = await session.execute(
            select(CompetitorInsight.youtube_video_id).where(CompetitorInsight.youtube_video_id.in_(video_ids))
        )
        already_scouted = {row[0] for row in existing.all()}

    best_id, best_views = None, 0
    for video_id, views in views_by_id.items():
        if video_id in already_scouted or views < MIN_VIEW_COUNT:
            continue
        if views > best_views:
            best_id, best_views = video_id, views

    if best_id is None:
        return None

    snippet = snippets_by_id[best_id]
    insight = CompetitorInsight(
        id=uuid.uuid4(),
        sub_niche=sub_niche["name"],
        youtube_video_id=best_id,
        title=snippet["title"],
        channel_title=snippet.get("channelTitle"),
        view_count=best_views,
        published_at=datetime.strptime(snippet["publishedAt"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc),
        status="found",
    )
    async with get_session() as session:
        session.add(insight)
        await session.commit()
    return insight


async def _analyze_candidate(insight_id: uuid.UUID) -> None:
    vidpulse = VidPulseClient()
    async with get_session() as session:
        insight = await session.get(CompetitorInsight, insight_id)
        video_url = f"https://www.youtube.com/watch?v={insight.youtube_video_id}"

    try:
        video_id = await vidpulse.submit_video_url(video_url)
        analysis_id = await vidpulse.start_analysis(video_id)
        analysis = await vidpulse.wait_for_analysis(analysis_id)
    except Exception:
        async with get_session() as session:
            fresh = await session.get(CompetitorInsight, insight_id)
            fresh.status = "failed"
            await session.commit()
        raise

    async with get_session() as session:
        fresh = await session.get(CompetitorInsight, insight_id)
        if analysis["status"] == "done":
            llm_report = analysis.get("llm_report_json") or {}
            structural = llm_report.get("structural_pattern") or {}
            # Deliberately only the abstracted shape - never
            # alt_hook_lines/risky_regions/seo/transcript, which could
            # carry another creator's actual wording downstream.
            fresh.hook_type = (llm_report.get("hook") or {}).get("type")
            fresh.structural_pattern_summary = structural.get("summary")
            fresh.structural_pattern_beats = structural.get("beats")
            fresh.pulse_score = analysis.get("pulse_score")
            fresh.vidpulse_report_url = vidpulse.report_url(analysis_id)
            fresh.status = "analyzed"
            fresh.analyzed_at = datetime.now(timezone.utc)
        else:
            fresh.status = "failed"
        await session.commit()


async def run_competitor_scout(channel_id: uuid.UUID) -> dict | None:
    """`channel_id` only matters for discovery (which channel's
    config/channels/<slug>/sub_niches.yaml to scout) - the analyze phase
    picks up whatever's oldest in CompetitorInsight regardless of which
    channel's discovery run found it, since a structural pattern (hook
    type/pacing shape) is useful signal across niches, not owned by one."""
    async with get_session() as session:
        result = await session.execute(
            select(CompetitorInsight)
            .where(CompetitorInsight.status == "found")
            .order_by(CompetitorInsight.collected_at.asc())
            .limit(1)
        )
        pending = result.scalar_one_or_none()

    if pending is not None:
        await _analyze_candidate(pending.id)
        return {"action": "analyzed", "youtube_video_id": pending.youtube_video_id}

    candidate = await _discover_candidate(channel_id)
    if candidate is None:
        return None
    return {"action": "discovered", "youtube_video_id": candidate.youtube_video_id, "sub_niche": candidate.sub_niche}
