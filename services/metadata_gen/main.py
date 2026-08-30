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
    # No explicit timeout meant arq's default of 300s, which this job
    # outgrew. Two things push it past that:
    #
    # - The prompt carries a summary of every scene, and scene counts have
    #   drifted from the "15-25" this pipeline was written for to an
    #   average of 43 and a maximum of 94. Chapter timings also ffprobe
    #   each scene's audio.
    # - The model chain now walks past whichever providers are down, and
    #   each entry gets two attempts before the next. That is deliberate
    #   (see shared/llm_client.py) but it costs real seconds when the
    #   configured model is dead - on 2026-08-30 three jobs died at
    #   exactly 300.04s having only got past the first, credit-exhausted
    #   model.
    #
    # 30 minutes covers a full walk of the chain on a long video while
    # still killing a genuinely wedged job rather than holding the queue.
    job_timeout = 1800
