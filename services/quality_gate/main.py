from arq.connections import RedisSettings

from shared.config import settings
from shared.job_alert import stage_alert
from services.quality_gate.generator import run_quality_gate


@stage_alert("quality_gate")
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
    # Found live 2026-08-25: arq's default max_jobs=10 let up to 10
    # check_quality jobs run truly concurrently inside this ONE
    # container, on top of whatever enqueue_up_to's own application-
    # level cap dispatched - a day of repeated redeploy interruptions
    # left a pile of arq's own auto-retries (try=2, try=3...) queued
    # alongside fresh manual dispatches, and arq happily ran all of them
    # at once. Each one submits its own VidPulse analysis, so 10
    # simultaneous submissions starved each other for VidPulse's CPU
    # badly enough that every single one blew past even the generous
    # 9300s polling ceiling and failed - a self-inflicted pile-up, not a
    # capacity problem with any one video. max_jobs=1 makes this
    # container genuinely run one check_quality job at a time
    # regardless of how many are queued/retrying, so VidPulse only ever
    # sees one submission from this service at once.
    max_jobs = 1
