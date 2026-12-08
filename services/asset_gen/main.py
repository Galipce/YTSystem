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
    # One video at a time (spec 0010, B-19). Every job starts with a long
    # Claude scene breakdown, and claude_text runs one CLI at a time: with
    # several jobs here the breakdowns queued behind each other and the
    # waiting ones gave up (2026-12-08). Jobs enqueued for other videos wait
    # in this queue and are claimed in claim_oldest_video's per-channel
    # order. (Was 10 since 2026-08-23, when the providers were remote APIs
    # with no shared turn.)
    max_jobs = 1
