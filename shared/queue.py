from arq import create_pool
from arq.connections import ArqRedis, RedisSettings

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
