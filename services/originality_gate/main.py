from arq.connections import RedisSettings

from shared.config import settings
from shared.job_alert import stage_alert
from services.originality_gate.checker import run_originality_gate


@stage_alert("originality_gate")
async def check_originality(ctx) -> dict | None:
    return await run_originality_gate()


class WorkerSettings:
    queue_name = "originality_gate"
    functions = [check_originality]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
