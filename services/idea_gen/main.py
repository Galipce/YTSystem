import uuid

from arq.connections import RedisSettings

from shared.config import settings
from shared.job_alert import stage_alert
from services.idea_gen.generator import run_idea_gen


@stage_alert("idea_gen")
async def generate_idea(ctx, channel_id: str) -> str:
    return await run_idea_gen(uuid.UUID(channel_id))


class WorkerSettings:
    queue_name = "idea_gen"
    functions = [generate_idea]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
