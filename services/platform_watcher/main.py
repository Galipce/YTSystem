from arq.connections import RedisSettings

from shared.config import settings
from services.platform_watcher.watcher import run_watch


async def watch_platform(ctx) -> int:
    return await run_watch()


class WorkerSettings:
    queue_name = "platform_watcher"
    functions = [watch_platform]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
