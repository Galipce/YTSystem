"""YouTube Data API quota guard.

Per CLAUDE.md section 8: all YouTube Data API calls must go through here,
cache-first, so the shared 10,000 unit/day budget is never exceeded blind.

M0 ships the counter/guard only. Callers (M1+ services) are responsible for
checking the cache before calling the API at all, and for calling
`consume()` after a real API call.
"""

from datetime import datetime, timezone

from redis.asyncio import Redis

from shared.config import settings

_KEY_PREFIX = "yt_quota"


def _today_key() -> str:
    return f"{_KEY_PREFIX}:{datetime.now(timezone.utc):%Y-%m-%d}"


class QuotaExceeded(Exception):
    pass


class YouTubeQuotaTracker:
    def __init__(self, redis: Redis | None = None):
        self._redis = redis or Redis.from_url(settings.redis_url)

    async def remaining(self) -> int:
        used = await self._redis.get(_today_key())
        return settings.youtube_daily_quota_units - int(used or 0)

    async def consume(self, units: int) -> int:
        if await self.remaining() < units:
            raise QuotaExceeded(f"Requested {units} units, insufficient quota remaining today")
        key = _today_key()
        new_total = await self._redis.incrby(key, units)
        await self._redis.expire(key, 60 * 60 * 48)
        return new_total
