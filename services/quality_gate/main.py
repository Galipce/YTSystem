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
    #
    # Bumped 5700->9600 (2026-08-25) alongside VidPulse's own job_timeout
    # and shared/vidpulse_client.py's wait_for_analysis timeout_s (see
    # that file's comment) - 5700 was routinely too short on its own,
    # found live via repeated TimeoutErrors on the VidPulse side. Kept
    # ~300s above the polling ceiling so a real failure there still
    # surfaces cleanly instead of this arq timeout racing it.
    job_timeout = 9600
