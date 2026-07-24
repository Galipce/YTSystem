from arq.connections import RedisSettings

from shared.config import settings
from services.trend_collector.collector import run_collection


async def collect_trends(ctx) -> int:
    count = await run_collection()
    return count


class WorkerSettings:
    queue_name = "trend_collector"
    functions = [collect_trends]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
