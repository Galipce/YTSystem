from arq.connections import RedisSettings

from shared.config import settings
from services.script_gen.generator import run_script_gen


async def generate_script(ctx) -> str | None:
    return await run_script_gen()


class WorkerSettings:
    queue_name = "script_gen"
    functions = [generate_script]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
