from arq.connections import RedisSettings

from shared.config import settings
from shared.job_alert import stage_alert
from services.uploader.generator import run_uploader


@stage_alert("uploader")
async def upload_video(ctx) -> str | None:
    return await run_uploader()


class WorkerSettings:
    queue_name = "uploader"
    functions = [upload_video]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    # A resumable upload of a full video file can outrun arq's default
    # 300s job timeout on a slow link - same fix as quality_gate.
    job_timeout = 5700
