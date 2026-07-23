from arq import create_pool
from arq.connections import ArqRedis, RedisSettings

from shared.config import settings


def redis_settings() -> RedisSettings:
    return RedisSettings.from_dsn(settings.redis_url)


async def get_arq_pool() -> ArqRedis:
    return await create_pool(redis_settings())


async def enqueue(function_name: str, *args, **kwargs):
    pool = await get_arq_pool()
    try:
        return await pool.enqueue_job(function_name, *args, **kwargs)
    finally:
        await pool.close()
