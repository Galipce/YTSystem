from arq.connections import RedisSettings

from shared.config import settings
from services.quality_gate.generator import run_quality_gate


async def check_quality(ctx) -> dict | None:
    return await run_quality_gate()


class WorkerSettings:
    queue_name = "quality_gate"
    functions = [check_quality]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    # VidPulse's real ASR/scene-detection pipeline can take 30-40+ minutes
    # per video on this VPS (CPU-only) - the default 300s arq job timeout
    # would kill the job mid-analysis, so this queue gets a much longer one.
    job_timeout = 5700
