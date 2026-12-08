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
    # Spec 0011: one idea at a time, so two queued jobs for the same channel
    # run one after the other and the second sees the first one's video
    # (run_idea_gen checks production_hold before any Claude request).
    max_jobs = 1
