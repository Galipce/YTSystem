from arq.connections import RedisSettings

from shared.config import settings
from services.uploader.generator import run_uploader


async def upload_video(ctx) -> str | None:
    return await run_uploader()


class WorkerSettings:
    queue_name = "uploader"
    functions = [upload_video]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
