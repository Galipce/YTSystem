from arq.connections import RedisSettings

from shared.config import settings
from shared.job_alert import stage_alert
from services.metadata_gen.generator import run_metadata_gen


@stage_alert("metadata_gen")
async def generate_metadata(ctx) -> str | None:
    return await run_metadata_gen()


class WorkerSettings:
    queue_name = "metadata_gen"
    functions = [generate_metadata]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
