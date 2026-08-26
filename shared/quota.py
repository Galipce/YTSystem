"""YouTube Data API quota guard.

Per CLAUDE.md section 8: all YouTube Data API calls must go through here,
cache-first, so each channel's own daily budget is never exceeded blind.

M0 ships the counter/guard only. Callers (M1+ services) are responsible for
checking the cache before calling the API at all, and for calling
`consume()` after a real API call.
"""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from redis.asyncio import Redis

from shared.config import settings

_KEY_PREFIX = "yt_quota"

# YouTube resets each project's daily quota at midnight PACIFIC, not UTC
# (Google Cloud console reports quota usage on that same Pacific day
# boundary). Keying this counter by UTC date instead - the original
# implementation - drifts out of sync for the 7-8 hours between 00:00
# UTC and midnight PT: our counter rolls over to a fresh 10,000 while
# YouTube is still counting the previous quota day, so the guard waves
# through calls that YouTube itself then rejects with a real 403
# quotaExceeded. Found 2026-08-26 (21:28 UTC / 14:28 PDT), 2.5 hours
# before that window opened. America/Los_Angeles, not a fixed -7/-8
# offset, so this stays correct across the PST/PDT transition.
_QUOTA_TIMEZONE = ZoneInfo("America/Los_Angeles")


class QuotaExceeded(Exception):
    pass


class YouTubeQuotaTracker:
    """Keyed per channel_id - each channel is very likely its own separate
    Google Cloud OAuth client/project (confirmed pattern: the sibling
    "Petrichor" project already has a fully separate client_id from this
    one), meaning a genuinely separate 10,000-unit/day quota pool per
    channel. A single global key here would let one channel's usage starve
    another's budget."""

    def __init__(self, redis: Redis | None = None, *, channel_id: str, daily_quota_units: int):
        self._redis = redis or Redis.from_url(settings.redis_url)
        self._channel_id = channel_id
        self._daily_quota_units = daily_quota_units

    def _today_key(self) -> str:
        """Pacific date, not UTC - see _QUOTA_TIMEZONE's comment."""
        pacific_now = datetime.now(timezone.utc).astimezone(_QUOTA_TIMEZONE)
        return f"{_KEY_PREFIX}:{self._channel_id}:{pacific_now:%Y-%m-%d}"

    async def remaining(self) -> int:
        used = await self._redis.get(self._today_key())
        return self._daily_quota_units - int(used or 0)

    async def consume(self, units: int) -> int:
        if await self.remaining() < units:
            raise QuotaExceeded(f"Requested {units} units, insufficient quota remaining today")
        key = self._today_key()
        new_total = await self._redis.incrby(key, units)
        await self._redis.expire(key, 60 * 60 * 48)
        return new_total
