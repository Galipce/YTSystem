from arq.connections import RedisSettings

from shared.config import settings
from services.niche_analyzer.scorer import run_scoring


async def analyze_niches(ctx) -> int:
    return await run_scoring()


class WorkerSettings:
    queue_name = "niche_analyzer"
    functions = [analyze_niches]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
