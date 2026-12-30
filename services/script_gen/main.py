from arq.connections import RedisSettings

from shared.config import settings
from shared.job_alert import stage_alert
from services.script_gen.facts import run_fact_check
from services.script_gen.generator import run_script_gen


@stage_alert("script_gen")
async def generate_script(ctx) -> str | None:
    return await run_script_gen()


@stage_alert("fact_check")
async def check_facts(ctx) -> str | None:
    """Spec 0030: here and not in a container of its own - the server has 5 GB of memory."""
    return await run_fact_check()


class WorkerSettings:
    queue_name = "script_gen"
    functions = [generate_script, check_facts]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    # Spec 0027: the draft and its one rewrite, two attempts each, at SCRIPT_TIME_LIMIT_S plus the
    # 20 s queue margin and the pause between attempts: 4 x 380 s + 2 x 2 s. arq's default 300 s
    # killed the job mid-rewrite.
    job_timeout = 1560
    # One script at a time: claude_text runs one request at a time anyway.
    max_jobs = 1
