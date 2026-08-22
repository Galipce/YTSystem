"""Collects demand signals: Google Trends rising queries + YouTube trending
snapshot + YouTube's own autocomplete suggestions, per category keyword
seed and geo list in config/niches.yaml (CLAUDE.md 5.1/5.2).

Google Trends access goes through pytrends, an unofficial scraper that
commonly gets rate-limited/CAPTCHA'd from datacenter IPs (documented risk,
not solved here — failures are logged and skipped, never crash the job).
Confirmed for real on this VPS: every pytrends call now fails with a 429
("TooManyRequestsError"), across every niche, not just one - a shared
datacenter IP eventually gets rate-limited this way and there's no fix
from this side. youtube_autocomplete below is a second, independent
demand signal that keeps working when that happens - it's not a Trends
replacement (no rising-% volume data), but it returns real phrasings
people actually type into YouTube search, which is exactly what
idea_gen/metadata_gen need for query-matching (see youtube-strategist
audit, 2026-08-17: the channel's own top-ranked video for its own exact
title still gets 0 views - the gap is query selection, not indexing).
"""

import asyncio
import logging
import uuid
from pathlib import Path

import httpx
import yaml
from sqlalchemy import insert

from shared.db import get_default_channel, get_session
from shared.models import TrendSnapshot
from shared.youtube_client import YouTubeClient

logger = logging.getLogger(__name__)

NICHES_CONFIG = Path(__file__).resolve().parents[2] / "config" / "niches.yaml"
AUTOCOMPLETE_URL = "https://suggestqueries.google.com/complete/search"


def _load_config() -> tuple[dict[str, list[str]], list[str]]:
    data = yaml.safe_load(NICHES_CONFIG.read_text())
    keywords = {entry["niche"]: entry["keywords"] for entry in data["categories"]}
    return keywords, data["geos"]


def _fetch_rising_queries_sync(keyword: str, geo: str) -> list[tuple[str, float]]:
    """Blocking pytrends call — run via asyncio.to_thread."""
    from pytrends.request import TrendReq

    pytrends = TrendReq(hl="en-US", tz=360)
    pytrends.build_payload([keyword], timeframe="today 3-m", geo=geo)
    related = pytrends.related_queries()
    rising = related.get(keyword, {}).get("rising")
    if rising is None or rising.empty:
        return []
    return [(str(row["query"]), float(row["value"])) for _, row in rising.iterrows()]


async def collect_google_trends(niche_keywords: dict[str, list[str]], geos: list[str]) -> list[dict]:
    rows = []
    for niche, keywords in niche_keywords.items():
        for keyword in keywords:
            for geo in geos:
                try:
                    rising = await asyncio.to_thread(_fetch_rising_queries_sync, keyword, geo)
                except Exception as exc:
                    logger.warning("pytrends failed for %r (%s/%s): %s", keyword, niche, geo, exc)
                    continue
                for query, value in rising:
                    rows.append(
                        {
                            "source": "google_trends",
                            "geo": geo,
                            "category": niche,
                            "keyword": query,
                            "metric_type": "rising_pct",
                            "value": value,
                        }
                    )
    return rows


async def collect_youtube_autocomplete(niche_keywords: dict[str, list[str]], geos: list[str]) -> list[dict]:
    """YouTube's own search-box suggestions for each seed keyword - real
    query phrasings, no API key/quota needed. `value` is the suggestion's
    rank inverted (first = 10, last = 1) so downstream "highest value"
    sorting still surfaces the most-relevant phrasing first; there's no
    real volume number in an autocomplete response the way Trends has a
    rising-% figure."""
    rows = []
    async with httpx.AsyncClient(timeout=10) as client:
        for niche, keywords in niche_keywords.items():
            for keyword in keywords:
                for geo in geos:
                    try:
                        resp = await client.get(
                            AUTOCOMPLETE_URL,
                            params={"client": "firefox", "ds": "yt", "hl": "en", "gl": geo.lower(), "q": keyword},
                        )
                        resp.raise_for_status()
                        suggestions = resp.json()[1]
                    except Exception as exc:
                        logger.warning("youtube_autocomplete failed for %r (%s/%s): %s", keyword, niche, geo, exc)
                        continue
                    for rank, suggestion in enumerate(suggestions[:10]):
                        rows.append(
                            {
                                "source": "youtube_autocomplete",
                                "geo": geo,
                                "category": niche,
                                "keyword": suggestion,
                                "metric_type": "suggestion_rank",
                                "value": float(10 - rank),
                            }
                        )
    return rows


async def collect_youtube_trending(geos: list[str]) -> list[dict]:
    rows = []
    async with get_session() as session:
        channel = await get_default_channel(session)
    client = YouTubeClient(channel)
    for geo in geos:
        try:
            videos = await client.get_trending_videos(region_code=geo, max_results=25)
        except Exception as exc:
            logger.warning("YouTube trending fetch failed for %s: %s", geo, exc)
            continue
        for video in videos:
            title = video.get("snippet", {}).get("title", "")
            view_count = video.get("statistics", {}).get("viewCount")
            if not title or view_count is None:
                continue
            rows.append(
                {
                    "source": "youtube_trending",
                    "geo": geo,
                    "category": video.get("snippet", {}).get("categoryId"),
                    "keyword": title,
                    "metric_type": "view_count",
                    "value": float(view_count),
                }
            )
    return rows


async def run_collection() -> int:
    niche_keywords, geos = _load_config()
    trends_rows = await collect_google_trends(niche_keywords, geos)
    autocomplete_rows = await collect_youtube_autocomplete(niche_keywords, geos)
    youtube_rows = await collect_youtube_trending(geos)
    all_rows = trends_rows + autocomplete_rows + youtube_rows

    if not all_rows:
        return 0

    async with get_session() as session:
        await session.execute(
            insert(TrendSnapshot),
            [{**row, "id": uuid.uuid4()} for row in all_rows],
        )
        await session.commit()

    return len(all_rows)
