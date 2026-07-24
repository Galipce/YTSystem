from arq.connections import RedisSettings

from shared.config import settings
from services.report_builder.builder import run_build


async def build_report(ctx) -> str:
    return await run_build()


class WorkerSettings:
    queue_name = "report_builder"
    functions = [build_report]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
