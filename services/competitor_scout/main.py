import uuid

from arq.connections import RedisSettings

from shared.config import settings
from services.competitor_scout.generator import run_competitor_scout


async def scout_competitors(ctx, channel_id: str) -> dict | None:
    return await run_competitor_scout(uuid.UUID(channel_id))


class WorkerSettings:
    queue_name = "competitor_scout"
    functions = [scout_competitors]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    # Analysis phase submits to VidPulse and waits for a real result -
    # can take up to ~90 minutes on this VPS's CPU-only pipeline (see
    # shared/vidpulse_client.py's wait_for_analysis default timeout).
    job_timeout = 5700
