from arq.connections import RedisSettings

from shared.config import settings
from services.assembler.renderer import run_assembler


async def assemble_video(ctx) -> str | None:
    return await run_assembler()


class WorkerSettings:
    queue_name = "assembler"
    functions = [assemble_video]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
