from arq.connections import RedisSettings

from shared.config import settings
from shared.job_alert import stage_alert
from services.thumbnail_gen.generator import run_thumbnail_gen


@stage_alert("thumbnail_gen")
async def generate_thumbnail(ctx) -> str | None:
    return await run_thumbnail_gen()


class WorkerSettings:
    queue_name = "thumbnail_gen"
    functions = [generate_thumbnail]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
