from arq.connections import RedisSettings

from shared.config import settings
from services.asset_gen.generator import run_asset_gen


async def generate_assets(ctx) -> str | None:
    return await run_asset_gen()


class WorkerSettings:
    queue_name = "asset_gen"
    functions = [generate_assets]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
