from arq.connections import RedisSettings

from shared.config import settings
from services.analytics_collector.generator import run_analytics_collector


async def collect_analytics(ctx) -> int:
    return await run_analytics_collector()


class WorkerSettings:
    queue_name = "analytics_collector"
    functions = [collect_analytics]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
