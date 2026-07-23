"""arq scheduler: runs cron jobs only, never queue-consumed job functions.

M1+ services register periodic triggers here (trend-collector polling,
platform-watcher RSS checks, analytics pulls at +48h/+7d). M0 ships a
5-minute heartbeat so the container's liveness is provable end-to-end.
"""

from datetime import datetime, timezone

import redis.asyncio as redis
from arq import cron
from arq.connections import RedisSettings

from shared.config import settings

HEARTBEAT_KEY = "scheduler:heartbeat"


async def heartbeat(ctx) -> None:
    r = redis.Redis.from_url(settings.redis_url)
    try:
        await r.set(HEARTBEAT_KEY, datetime.now(timezone.utc).isoformat())
    finally:
        await r.aclose()


class WorkerSettings:
    cron_jobs = [cron(heartbeat, minute=set(range(0, 60, 5)))]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
