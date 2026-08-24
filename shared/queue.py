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
    (see docs/adr/0002-phase1-service-topology.md) instead of arq's default
    queue; only a worker whose WorkerSettings.queue_name matches will run it.
    """
    pool = await get_arq_pool()
    try:
        return await pool.enqueue_job(function_name, *args, _queue_name=queue_name, **kwargs)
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
