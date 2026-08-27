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
    # Explicit 1, not arq's default 10. This is the most CPU-hungry stage
    # in the system - ffmpeg encoding every scene clip, then the concat,
    # CTA overlay, loudness pass and Shorts cuts - and it was the only
    # heavy stage with no cap.
    #
    # Found live 2026-08-27, and it broke something outside this repo: a
    # backlog of 9 videos cleared at once drove this container to 455%
    # CPU on a 6-core VPS already at load ~20, which starved the
    # Petrichor livestream sharing that box. YouTube reported its
    # incoming stream as "Video output low - not receiving enough video
    # to maintain smooth streaming", health "bad", and the broadcast
    # never came up properly.
    #
    # Batch work has to yield to the always-on service: rendering a
    # backlog an hour slower costs nothing, a 24/7 stream degrading
    # costs the channel. asset_gen keeps its higher cap because its work
    # is I/O-bound (API calls), not CPU-bound like this.
    max_jobs = 1
