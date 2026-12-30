"""Spec 0024 (Requirement 9): declare English as the audio language of every existing video.

The channel audit of 2026-12-16 found `defaultAudioLanguage` unset on most uploads of both
channels (the uploader never sent it before spec 0024). This backfill, run daily by the
scheduler (11:00 UTC) until nothing is left:

- reads every upload through the channel's uploads playlist and each video's live snippet;
- skips a video that already declares any audio language;
- resends the live snippet unchanged (title, description, tags, category, default language as
  YouTube holds them - a title changed in Studio survives) and adds only the audio language
  (plan R-12, `YouTubeClient.set_audio_language`);
- updates at most 100 videos per channel per Pacific quota day (counted in redis);
- before each update checks the channel's remaining quota: remaining - 50 must stay at or above
  7,000 units (a full day of uploads: two long-form videos and their Shorts, review round 1 M-1),
  so it never makes an upload wait or fail (7,050 allows one update, 7,049 none);
- can run again safely: a second run finds nothing to change.
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from redis.asyncio import Redis
from sqlalchemy import select

from shared.config import settings
from shared.db import get_session
from shared.models import Channel
from shared.youtube_client import COST_PLAYLIST_INSERT, COST_VIDEOS_INSERT, COST_VIDEOS_UPDATE, YouTubeClient

logger = logging.getLogger(__name__)

AUDIO_LANGUAGE = "en"
DAILY_CAP = 100  # videos per channel per Pacific quota day
# A day of uploads always stays available (services/uploader): a long-form video is the insert, its
# localizations, its thumbnail and two playlist adds ("all episodes" + its sub-niche); a Short is
# the insert and the "all episodes" add. Up to two videos per channel per day
# (settings.daily_review_limit), plus a margin. Known trap: thumbnails.set costs 50 at YouTube but
# the quota tracker does not count it (YouTubeClient.set_video_thumbnail), so it is added here.
COST_THUMBNAILS_SET = 50
LONG_FORM_UPLOAD_COST = (COST_VIDEOS_INSERT + COST_VIDEOS_UPDATE + COST_THUMBNAILS_SET
                         + 2 * COST_PLAYLIST_INSERT)  # 1,800
SHORT_UPLOAD_COST = COST_VIDEOS_INSERT + COST_PLAYLIST_INSERT  # 1,650
UPLOADS_PER_DAY = 2
QUOTA_MARGIN = 100
QUOTA_FLOOR = UPLOADS_PER_DAY * (LONG_FORM_UPLOAD_COST + SHORT_UPLOAD_COST) + QUOTA_MARGIN  # 7,000
UPDATE_COST = COST_VIDEOS_UPDATE  # 50
_PACIFIC = ZoneInfo("America/Los_Angeles")  # YouTube's quota day (shared/quota.py)


def may_update(remaining: int) -> bool:
    """One more update keeps the channel at or above the floor."""
    return remaining - UPDATE_COST >= QUOTA_FLOOR


class DayCounter:
    """Updates made today for one channel, keyed by the Pacific quota day."""

    def __init__(self, redis: Redis, channel_id: str, now=None):
        self._redis = redis
        self._now = now or (lambda: datetime.now(timezone.utc))
        self._channel_id = channel_id

    def _key(self) -> str:
        return f"audio_backfill:{self._channel_id}:{self._now().astimezone(_PACIFIC):%Y-%m-%d}"

    async def get(self) -> int:
        return int(await self._redis.get(self._key()) or 0)

    async def incr(self) -> int:
        key = self._key()
        value = await self._redis.incr(key)
        await self._redis.expire(key, 60 * 60 * 48)
        return int(value)


@dataclass
class Result:
    updated: int = 0
    already_set: int = 0
    left: int = 0
    stopped: str | None = None  # "daily cap" | "quota floor" | None (nothing left to do)


async def backfill_channel(client, counter) -> Result:
    result = Result()
    done = await counter.get()
    if done >= DAILY_CAP:
        result.stopped = "daily cap"
        return result
    if not may_update(await client.remaining_quota()):
        result.stopped = "quota floor"
        return result
    ids = await client.list_upload_ids()
    snippets = await client.get_video_snippets(ids)
    todo = [vid for vid in ids if vid in snippets and not snippets[vid].get("defaultAudioLanguage")]
    result.already_set = sum(1 for vid in ids if snippets.get(vid, {}).get("defaultAudioLanguage"))
    for vid in todo:
        if done >= DAILY_CAP:
            result.stopped = "daily cap"
            break
        if not may_update(await client.remaining_quota()):
            result.stopped = "quota floor"
            break
        await client.set_audio_language(vid, snippets[vid], AUDIO_LANGUAGE)
        done = await counter.incr()
        result.updated += 1
    result.left = len(todo) - result.updated
    return result


async def run(session_factory=get_session, client_factory=YouTubeClient, redis: Redis | None = None) -> dict:
    """Every active channel with YouTube access, one after the other. A channel that fails is
    logged and the next one still runs. Returns {slug: Result | error text}."""
    async with session_factory() as session:
        channels = (await session.execute(
            select(Channel).where(Channel.status == "active", Channel.youtube_refresh_token.is_not(None))
            .order_by(Channel.slug)
        )).scalars().all()
    redis = redis or Redis.from_url(settings.redis_url)
    out: dict = {}
    for channel in channels:
        try:
            result = await backfill_channel(client_factory(channel), DayCounter(redis, str(channel.id)))
        except Exception as exc:
            logger.warning("audio_backfill: %s failed: %s: %s", channel.slug, type(exc).__name__, exc)
            out[channel.slug] = f"{type(exc).__name__}: {exc}"
            continue
        logger.info("audio_backfill: %s - %d set to English, %d already declared, %d left (%s)", channel.slug,
                    result.updated, result.already_set, result.left, result.stopped or "done")
        out[channel.slug] = result
    return out
