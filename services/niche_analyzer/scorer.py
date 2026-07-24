"""Niche scoring model per CLAUDE.md section 5.2 (weights sum to 100):

    demand 25 | competition weakness 20 | RPM/geo value 20
    | producibility 15 | policy risk (inverse) 10 | multilingual scale 10

Reads trend_snapshots (demand) written by trend_collector, hits the
YouTube Data API once per niche (one representative keyword, to keep
search.list quota cost down — 100 units/call) for competition weakness,
and reads the static config/*.yaml heuristics for the rest. Writes one
row per niche to niche_scores.

Demand fallback: Google Trends (pytrends) is commonly rate-limited from
datacenter IPs (docs/open-questions.md #4) — when trend_snapshots has no
fresh google_trends rows for a niche, demand falls back to a YouTube
search-volume proxy (average view count of the niche's top search
results) instead of a flat neutral default, so scores keep differentiating
on real signal even during a Trends outage.
"""

import logging
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml
from sqlalchemy import insert, select

from shared.db import get_session
from shared.models import NicheScore, TrendSnapshot
from shared.youtube_client import YouTubeClient

logger = logging.getLogger(__name__)

CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"
GEO = "US"
LOOKBACK = timedelta(days=7)
COMPETITION_SUBS_CAP = 5_000_000
DEMAND_RISING_PCT_CAP = 2000.0
DEMAND_VIEWS_CAP = 3_000_000


def _load_config() -> tuple[list[dict], dict]:
    niches = yaml.safe_load((CONFIG_DIR / "niches.yaml").read_text()).get(GEO, [])
    rpm = yaml.safe_load((CONFIG_DIR / "rpm-benchmarks.yaml").read_text()).get(GEO, {})
    return niches, rpm


async def _youtube_signals(client: YouTubeClient, keyword: str) -> tuple[float, float]:
    """One search.list call, reused for both competition weakness (channel
    subscriber counts) and a demand proxy (video view counts) — avoids a
    second 100-unit search call per niche."""
    try:
        results = await client.search_videos(keyword, region_code=GEO, max_results=5)
        video_ids = [item["id"]["videoId"] for item in results if "id" in item and "videoId" in item["id"]]
        channel_ids = list({item["snippet"]["channelId"] for item in results if "snippet" in item})
        channels = await client.get_channel_stats(channel_ids)
        videos = await client.get_video_stats(video_ids)
        subs = [int(c["statistics"].get("subscriberCount", 0)) for c in channels if "statistics" in c]
        views = [int(v["statistics"].get("viewCount", 0)) for v in videos if "statistics" in v]
    except Exception as exc:
        logger.warning("YouTube signal lookup failed for %r: %s", keyword, exc)
        return 50.0, 40.0  # neutral defaults on API failure

    competition = 50.0
    if subs:
        avg_subs = sum(subs) / len(subs)
        competition = (1 - min(avg_subs, COMPETITION_SUBS_CAP) / COMPETITION_SUBS_CAP) * 100.0

    demand_proxy = 40.0
    if views:
        avg_views = sum(views) / len(views)
        demand_proxy = min(100.0, (avg_views / DEMAND_VIEWS_CAP) * 100.0)

    return competition, demand_proxy


async def _demand_score(niche: str, fallback: float) -> float:
    since = datetime.now(timezone.utc) - LOOKBACK
    async with get_session() as session:
        result = await session.execute(
            select(TrendSnapshot.value).where(
                TrendSnapshot.source == "google_trends",
                TrendSnapshot.category == niche,
                TrendSnapshot.metric_type == "rising_pct",
                TrendSnapshot.collected_at >= since,
            )
        )
        values = [row[0] for row in result.all()]
    if not values:
        return fallback  # pytrends outage (or simply no rising queries) -> YouTube search-volume proxy
    avg = sum(values) / len(values)
    return min(100.0, (avg / DEMAND_RISING_PCT_CAP) * 100.0)


def _rpm_score(niche: str, rpm_table: dict) -> float:
    entry = rpm_table.get(niche)
    if not entry:
        return 0.0
    midpoint = (entry["rpm_low"] + entry["rpm_high"]) / 2
    max_midpoint = max((e["rpm_low"] + e["rpm_high"]) / 2 for e in rpm_table.values())
    return (midpoint / max_midpoint) * 100.0 if max_midpoint else 0.0


async def run_scoring() -> int:
    niches, rpm_table = _load_config()
    client = YouTubeClient()
    rows = []

    for entry in niches:
        niche = entry["niche"]
        competition, demand_proxy = await _youtube_signals(client, entry["keywords"][0])
        demand = await _demand_score(niche, demand_proxy)
        rpm = _rpm_score(niche, rpm_table)
        producibility = float(entry["producibility"])
        policy_risk_score = 100.0 - float(entry["policy_risk"])
        multilingual = float(entry["multilingual_scalability"])

        total = (
            demand * 0.25
            + competition * 0.20
            + rpm * 0.20
            + producibility * 0.15
            + policy_risk_score * 0.10
            + multilingual * 0.10
        )

        rows.append(
            {
                "id": uuid.uuid4(),
                "niche": niche,
                "geo": GEO,
                "demand_score": demand,
                "competition_score": competition,
                "rpm_score": rpm,
                "producibility_score": producibility,
                "policy_risk_score": policy_risk_score,
                "multilingual_score": multilingual,
                "total_score": total,
            }
        )

    if not rows:
        return 0

    async with get_session() as session:
        await session.execute(insert(NicheScore), rows)
        await session.commit()

    return len(rows)
