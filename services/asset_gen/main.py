from arq.connections import RedisSettings

from shared.config import settings
from services.asset_gen.generator import run_asset_gen


async def generate_assets(ctx) -> str | None:
    return await run_asset_gen()


class WorkerSettings:
    queue_name = "asset_gen"
    functions = [generate_assets]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    # 15-25 scenes, each a sequential Kie.ai image (up to 600s poll) + TTS
    # call, routinely exceeds the default 300s arq job timeout - this was
    # silently killing every asset_gen run (see docker logs, TimeoutError
    # at 300.0x s). Same fix as quality_gate.
    job_timeout = 5700
