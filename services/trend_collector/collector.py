"""Collects demand signals: Google Trends rising queries + YouTube trending
snapshot, per niche keyword seed in config/niches.yaml (CLAUDE.md 5.1/5.2).

Google Trends access goes through pytrends, an unofficial scraper that
commonly gets rate-limited/CAPTCHA'd from datacenter IPs (documented risk,
not solved here — failures are logged and skipped, never crash the job).
"""

import asyncio
import logging
import uuid
from pathlib import Path

import yaml
from sqlalchemy import insert

from shared.db import get_session
from shared.models import TrendSnapshot
from shared.youtube_client import YouTubeClient

logger = logging.getLogger(__name__)

NICHES_CONFIG = Path(__file__).resolve().parents[2] / "config" / "niches.yaml"
GEO = "US"


def _load_niche_keywords() -> dict[str, list[str]]:
    data = yaml.safe_load(NICHES_CONFIG.read_text())
    return {entry["niche"]: entry["keywords"] for entry in data.get(GEO, [])}


def _fetch_rising_queries_sync(keyword: str) -> list[tuple[str, float]]:
    """Blocking pytrends call — run via asyncio.to_thread."""
    from pytrends.request import TrendReq

    pytrends = TrendReq(hl="en-US", tz=360)
    pytrends.build_payload([keyword], timeframe="today 3-m", geo=GEO)
    related = pytrends.related_queries()
    rising = related.get(keyword, {}).get("rising")
    if rising is None or rising.empty:
        return []
    return [(str(row["query"]), float(row["value"])) for _, row in rising.iterrows()]


async def collect_google_trends(niche_keywords: dict[str, list[str]]) -> list[dict]:
    rows = []
    for niche, keywords in niche_keywords.items():
        for keyword in keywords:
            try:
                rising = await asyncio.to_thread(_fetch_rising_queries_sync, keyword)
            except Exception as exc:
                logger.warning("pytrends failed for %r (%s): %s", keyword, niche, exc)
                continue
            for query, value in rising:
                rows.append(
                    {
                        "source": "google_trends",
                        "geo": GEO,
                        "category": niche,
                        "keyword": query,
                        "metric_type": "rising_pct",
                        "value": value,
                    }
                )
    return rows


async def collect_youtube_trending() -> list[dict]:
    rows = []
    try:
        client = YouTubeClient()
        videos = await client.get_trending_videos(region_code=GEO, max_results=25)
    except Exception as exc:
        logger.warning("YouTube trending fetch failed: %s", exc)
        return rows
    for video in videos:
        title = video.get("snippet", {}).get("title", "")
        view_count = video.get("statistics", {}).get("viewCount")
        if not title or view_count is None:
            continue
        rows.append(
            {
                "source": "youtube_trending",
                "geo": GEO,
                "category": video.get("snippet", {}).get("categoryId"),
                "keyword": title,
                "metric_type": "view_count",
                "value": float(view_count),
            }
        )
    return rows


async def run_collection() -> int:
    niche_keywords = _load_niche_keywords()
    trends_rows = await collect_google_trends(niche_keywords)
    youtube_rows = await collect_youtube_trending()
    all_rows = trends_rows + youtube_rows

    if not all_rows:
        return 0

    async with get_session() as session:
        await session.execute(
            insert(TrendSnapshot),
            [{**row, "id": uuid.uuid4()} for row in all_rows],
        )
        await session.commit()

    return len(all_rows)
