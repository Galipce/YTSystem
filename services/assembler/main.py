from arq.connections import RedisSettings

from shared.config import settings
from shared.job_alert import stage_alert
from services.assembler.renderer import run_assembler


@stage_alert("assembler")
async def assemble_video(ctx) -> str | None:
    return await run_assembler()


class WorkerSettings:
    queue_name = "assembler"
    functions = [assemble_video]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    # ffmpeg rendering 15-25 scene cuts + Shorts cut on this VPS's CPU can
    # exceed arq's default 300s job timeout, same failure mode found in
    # asset_gen - same fix as quality_gate.
    job_timeout = 5700
