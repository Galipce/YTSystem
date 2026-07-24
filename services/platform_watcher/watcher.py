"""Collects platform/policy changelog entries (CLAUDE.md section 5.1):
YouTube Official Blog RSS + Creator Insider's channel RSS. Both are public
feeds, no API key needed.

No AI summarization in M1 — raw title/link/date only. See
docs/open-questions.md for why (needs an LLM key not yet provisioned).
"""

import asyncio
import calendar
import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy.dialects.postgresql import insert as pg_insert

from shared.db import get_session
from shared.models import PolicyUpdate

logger = logging.getLogger(__name__)

FEEDS = {
    "youtube_blog": "https://blog.youtube/rss",
    "creator_insider": "https://www.youtube.com/feeds/videos.xml?channel_id=UCGg-UqjRgzhYDPJMr-9HXCg",
}


def _parse_feed_sync(url: str):
    import feedparser

    return feedparser.parse(url)


def _to_datetime(struct_time) -> datetime | None:
    if struct_time is None:
        return None
    return datetime.fromtimestamp(calendar.timegm(struct_time), tz=timezone.utc)


async def fetch_feed(source: str, url: str) -> list[dict]:
    try:
        parsed = await asyncio.to_thread(_parse_feed_sync, url)
    except Exception as exc:
        logger.warning("Failed to fetch feed %s (%s): %s", source, url, exc)
        return []

    rows = []
    for entry in parsed.get("entries", []):
        link = entry.get("link")
        title = entry.get("title")
        if not link or not title:
            continue
        rows.append(
            {
                "source": source,
                "title": title,
                "url": link,
                "summary": entry.get("summary"),
                "published_at": _to_datetime(entry.get("published_parsed")),
            }
        )
    return rows


async def run_watch() -> int:
    all_rows: list[dict] = []
    for source, url in FEEDS.items():
        all_rows.extend(await fetch_feed(source, url))

    if not all_rows:
        return 0

    inserted = 0
    async with get_session() as session:
        for row in all_rows:
            stmt = (
                pg_insert(PolicyUpdate)
                .values(id=uuid.uuid4(), **row)
                .on_conflict_do_nothing(index_elements=["url"])
            )
            result = await session.execute(stmt)
            inserted += result.rowcount or 0
        await session.commit()

    return inserted
