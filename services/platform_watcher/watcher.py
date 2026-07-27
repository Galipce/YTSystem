"""Collects platform/policy changelog entries (CLAUDE.md section 5.1):
YouTube Official Blog RSS + Creator Insider's channel RSS. Both are public
feeds, no API key needed.

Each newly-collected entry is summarized by one real Claude call
(Turkish, pipeline-relevance-aware) - see prompts/platform_watcher/v1.md.
Summarization only runs on rows genuinely new this pass (on_conflict_do_nothing
already keys off the URL), so re-running the watcher never re-summarizes.
"""

import asyncio
import calendar
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.dialects.postgresql import insert as pg_insert

from shared.db import get_session
from shared.llm_client import LLMClient
from shared.models import PolicyUpdate

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
PROMPT_PATH = ROOT / "prompts" / "platform_watcher" / "v1.md"

FEEDS = {
    "youtube_blog": "https://blog.youtube/rss",
    "creator_insider": "https://www.youtube.com/feeds/videos.xml?channel_id=UCGg-UqjRgzhYDPJMr-9HXCg",
}

SUMMARY_SCHEMA = {
    "type": "object",
    "properties": {
        "ai_summary": {"type": "string"},
        "relevance": {"type": "string", "enum": ["high", "medium", "low"]},
    },
    "required": ["ai_summary", "relevance"],
    "additionalProperties": False,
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


async def _summarize(row: dict) -> dict | None:
    prompt = PROMPT_PATH.read_text(encoding="utf-8").format(
        title=row["title"],
        source=row["source"],
        summary=row.get("summary") or "(no summary text provided by the feed)",
    )
    client = LLMClient()
    try:
        return await client.generate_json(prompt=prompt, schema=SUMMARY_SCHEMA, max_tokens=1024)
    except Exception as exc:
        logger.warning("platform_watcher: summarization failed for %s: %s", row["url"], exc)
        return None


async def run_watch() -> int:
    all_rows: list[dict] = []
    for source, url in FEEDS.items():
        all_rows.extend(await fetch_feed(source, url))

    if not all_rows:
        return 0

    inserted_ids: list[tuple[uuid.UUID, dict]] = []
    async with get_session() as session:
        for row in all_rows:
            new_id = uuid.uuid4()
            stmt = (
                pg_insert(PolicyUpdate)
                .values(id=new_id, **row)
                .on_conflict_do_nothing(index_elements=["url"])
                .returning(PolicyUpdate.id)
            )
            result = await session.execute(stmt)
            returned_id = result.scalar_one_or_none()
            if returned_id is not None:
                inserted_ids.append((returned_id, row))
        await session.commit()

    for policy_update_id, row in inserted_ids:
        summary = await _summarize(row)
        if summary is None:
            continue
        async with get_session() as session:
            policy_update = await session.get(PolicyUpdate, policy_update_id)
            if policy_update is not None:
                policy_update.ai_summary = summary["ai_summary"]
                policy_update.relevance = summary["relevance"]
                await session.commit()

    return len(inserted_ids)
