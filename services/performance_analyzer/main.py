from arq.connections import RedisSettings

from shared.config import settings
from services.performance_analyzer.generator import run_performance_analyzer


async def analyze_performance(ctx) -> int:
    return await run_performance_analyzer()


class WorkerSettings:
    queue_name = "performance_analyzer"
    functions = [analyze_performance]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
