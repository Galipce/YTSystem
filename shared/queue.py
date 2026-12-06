from arq import create_pool
from arq.connections import ArqRedis, RedisSettings
from sqlalchemy import func, select
from sqlalchemy.sql.expression import ColumnExpressionArgument

from shared.config import settings


def redis_settings() -> RedisSettings:
    return RedisSettings.from_dsn(settings.redis_url)


async def get_arq_pool() -> ArqRedis:
    return await create_pool(redis_settings())


async def enqueue(function_name: str, *args, queue_name: str | None = None, **kwargs):
    """Enqueue a job. `queue_name` routes it to a dedicated per-service queue
    (see docs/decisions/0002-phase1-service-topology.md) instead of arq's default
    queue; only a worker whose WorkerSettings.queue_name matches will run it.
    """
    pool = await get_arq_pool()
    try:
        return await pool.enqueue_job(function_name, *args, _queue_name=queue_name, **kwargs)
    finally:
        await pool.close()


async def queue_depth(queue_name: str) -> int:
    """How many jobs are already waiting on a service's queue.

    arq keeps a queue as a sorted set keyed by the queue name, so this is
    the pending count - jobs enqueued and not yet picked up.
    """
    pool = await get_arq_pool()
    try:
        return int(await pool.zcard(queue_name))
    finally:
        await pool.close()


async def enqueue_up_to(function_name: str, queue_name: str, max_concurrent: int, *conditions: ColumnExpressionArgument) -> int:
    """Enqueues one job per currently-eligible video, capped at
    max_concurrent - not a flat single enqueue. Chaining a stage's
    trigger off the *previous* stage's completion (see e.g.
    services/assembler/renderer.py) naturally fires once per video, which
    only ever gets ONE job running at a time even when several videos are
    independently sitting eligible for the same next stage - the fix
    isn't "trigger more often", it's "when triggering, sweep up whatever
    backlog is actually waiting" (claim_oldest_video, shared/db.py, is
    already safe for the resulting concurrent claims).

    max_concurrent is a capacity cap, not a backlog estimate - deliberately
    NOT the same number for every stage. Found live 2026-08-24: this VPS's
    6 cores are already oversubscribed (load average ~15) by two *other*
    tenants on the shared box (a livestream service + VidPulse's own
    worker, ~650% combined CPU), not by YTSystem's own services (each
    under 5% CPU). CPU-heavy stages here - assembler (ffmpeg) and
    quality_gate (triggers VidPulse's own CPU-bound analysis) - get a low
    cap so they don't pile onto an already-saturated CPU pool; I/O-bound
    stages (LLM/API calls, not local compute) can fan out further without
    that same risk.
    """
    from shared.db import get_session
    from shared.models import Video  # local import: shared.models imports shared.db's Base

    async with get_session() as session:
        count = await session.scalar(select(func.count()).select_from(Video).where(*conditions))
    dispatched = min(count or 0, max_concurrent)
    for _ in range(dispatched):
        await enqueue(function_name, queue_name=queue_name)
    return dispatched


async def trigger_idea_gen_if_room(channel_id, max_in_flight: int = 5) -> int:
    """Tops this channel up to max_in_flight videos in active production,
    queueing one idea per free slot and returning how many were queued. Without this,
    idea_gen's 6h cron kept creating a new video per channel regardless
    of how backed up that channel's own pipeline already was - found
    live 2026-08-24: one channel had accumulated 32 REJECTED + a dozen
    more sitting mid-pipeline while still getting a fresh idea every 6h,
    burning LLM budget on ideas that would just sit unworked for a long
    time.

    "In production" deliberately excludes PENDING_REVIEW/APPROVED/
    UPLOADED/PUBLISHED/ANALYZED/REJECTED - those states are no longer
    consuming this channel's automated-production capacity (a human has
    it, or it's dead), so they free a slot. Called from two event points
    (metadata_gen reaching PENDING_REVIEW, quality_gate rejecting) so a
    freed slot gets refilled immediately rather than waiting for the
    next 6h cron tick, which stays in place as the cadence ceiling/
    backstop, same reasoning as every other stage's chained trigger.
    """
    from shared.db import get_session
    from shared.models import Video, VideoState

    in_flight_states = [
        VideoState.IDEA,
        VideoState.SCRIPTED,
        VideoState.ORIGINALITY_PASSED,
        VideoState.ASSETS_READY,
        VideoState.ASSEMBLED,
    ]
    async with get_session() as session:
        count = await session.scalar(
            select(func.count()).select_from(Video).where(Video.channel_id == channel_id, Video.state.in_(in_flight_states))
        )
    # Fills the channel up to max_in_flight rather than adding a single
    # idea per call, and returns how many it queued.
    #
    # Adding one at a time only holds the cap when exactly one slot frees
    # at a time. It does not survive the cases that actually happen here:
    # a channel unpaused with a large backlog, several videos finishing
    # together, or a bulk re-processing pass. Measured 2026-09-11 with
    # both channels: delta_ledger sat at 1 in production and
    # mind_patterns at 0 new ideas for a day, because each 6h tick added
    # one and the pipeline drained faster than that.
    #
    # Explicit user instruction the same day: keep 5 in flight per
    # channel, always.
    room = max_in_flight - (count or 0)
    if room <= 0:
        return 0
    for _ in range(room):
        await enqueue("generate_idea", str(channel_id), queue_name="idea_gen")
    return room
