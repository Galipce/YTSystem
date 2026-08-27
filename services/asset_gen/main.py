from arq.connections import RedisSettings

from shared.config import settings
from shared.job_alert import stage_alert
from services.asset_gen.generator import run_asset_gen


@stage_alert("asset_gen")
async def generate_assets(ctx) -> str | None:
    return await run_asset_gen()


class WorkerSettings:
    queue_name = "asset_gen"
    functions = [generate_assets]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    # 15-25 scenes, each a sequential Kie.ai image (up to 600s poll) + TTS
    # call, routinely exceeds the default 300s arq job timeout - this was
    # silently killing every asset_gen run (see docker logs, TimeoutError
    # at 300.0x s). Same fix as quality_gate. Bumped again 2026-08-23:
    # 5700s (95min) still wasn't enough on the free NIM vision model's
    # bad days - real observed pace was ~4-5min/scene even for scenes
    # that ultimately succeed (every failed relevance-check attempt
    # before the one that passes still costs a full round trip), and a
    # 25-scene video at that pace can genuinely need over 2 hours. This
    # is an outer safety ceiling, not the expected duration - most runs
    # finish well under it.
    job_timeout = 10800
    # Explicit, not just relying on arq's own default (also 10): this
    # now matters for real, unlike before - trigger_asset_gen enqueues
    # one job per active channel (scheduler/main.py, 2026-08-23) so
    # claim_oldest_video's per-channel-fair SKIP LOCKED claiming can
    # actually run multiple videos concurrently in this one container
    # instead of always processing exactly one at a time. This workload
    # is I/O-bound (Pixabay/Kie.ai/Anthropic/ElevenLabs API calls), a
    # good fit for asyncio concurrency without needing separate replicas.
    max_jobs = 10
