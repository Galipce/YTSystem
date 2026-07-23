"""arq worker: consumes video-job queue functions.

M1+ services register their functions here (e.g. trend_collector's fetch
job, script_gen's generate job). M0 ships a single noop to prove the
container boots and can process a job end-to-end.
"""

from arq.connections import RedisSettings

from shared.config import settings


async def noop(ctx) -> str:
    return "ok"


class WorkerSettings:
    functions = [noop]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
