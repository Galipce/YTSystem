"""arq scheduler: runs cron jobs only, never queue-consumed job functions.

Cron jobs here don't do the work themselves — they enqueue a trigger job
onto each Phase 1 service's own queue (docs/adr/0002-phase1-service-topology.md),
so scheduling stays centralized while each service's container does its
own thing in isolation.
"""

from datetime import datetime, timezone

import redis.asyncio as redis
from arq import cron
from arq.connections import RedisSettings

from shared.config import settings
from shared.queue import enqueue

HEARTBEAT_KEY = "scheduler:heartbeat"


async def heartbeat(ctx) -> None:
    r = redis.Redis.from_url(settings.redis_url)
    try:
        await r.set(HEARTBEAT_KEY, datetime.now(timezone.utc).isoformat())
    finally:
        await r.aclose()


async def trigger_competitor_scout(ctx) -> None:
    await enqueue("scout_competitors", queue_name="competitor_scout")


async def trigger_trend_collection(ctx) -> None:
    await enqueue("collect_trends", queue_name="trend_collector")


async def trigger_platform_watch(ctx) -> None:
    await enqueue("watch_platform", queue_name="platform_watcher")


async def trigger_niche_analysis(ctx) -> None:
    await enqueue("analyze_niches", queue_name="niche_analyzer")


async def trigger_report_build(ctx) -> None:
    await enqueue("build_report", queue_name="report_builder")


async def trigger_idea_gen(ctx) -> None:
    await enqueue("generate_idea", queue_name="idea_gen")


async def trigger_script_gen(ctx) -> None:
    await enqueue("generate_script", queue_name="script_gen")


async def trigger_originality_gate(ctx) -> None:
    await enqueue("check_originality", queue_name="originality_gate")


async def trigger_asset_gen(ctx) -> None:
    await enqueue("generate_assets", queue_name="asset_gen")


async def trigger_assembler(ctx) -> None:
    await enqueue("assemble_video", queue_name="assembler")


async def trigger_thumbnail_gen(ctx) -> None:
    await enqueue("generate_thumbnail", queue_name="thumbnail_gen")


async def trigger_quality_gate(ctx) -> None:
    await enqueue("check_quality", queue_name="quality_gate")


async def trigger_metadata_gen(ctx) -> None:
    await enqueue("generate_metadata", queue_name="metadata_gen")


async def trigger_uploader(ctx) -> None:
    await enqueue("upload_video", queue_name="uploader")


async def trigger_analytics_collector(ctx) -> None:
    await enqueue("collect_analytics", queue_name="analytics_collector")


async def trigger_performance_analyzer(ctx) -> None:
    await enqueue("analyze_performance", queue_name="performance_analyzer")


class WorkerSettings:
    cron_jobs = [
        cron(heartbeat, minute=set(range(0, 60, 5))),
        # Runs early (well before idea_gen's 6:00 slot) since its analysis
        # phase can take up to ~90 minutes on VidPulse's CPU-only pipeline.
        cron(trigger_competitor_scout, hour={2}, minute={0}),
        cron(trigger_trend_collection, hour={3}, minute={0}),
        cron(trigger_platform_watch, hour={3, 15}, minute={15}),
        cron(trigger_niche_analysis, hour={4}, minute={0}),
        cron(trigger_report_build, weekday={0}, hour={5}, minute={0}),
        cron(trigger_idea_gen, hour={6}, minute={0}),
        cron(trigger_script_gen, hour={6}, minute={30}),
        cron(trigger_originality_gate, hour={7}, minute={0}),
        cron(trigger_asset_gen, hour={7}, minute={30}),
        cron(trigger_assembler, hour={8}, minute={0}),
        cron(trigger_thumbnail_gen, hour={8}, minute={30}),
        # VidPulse's real analysis can take up to ~90 minutes - starts
        # right after assembler/thumbnail_gen so it's had time to finish
        # before metadata_gen's slot (which now requires vidpulse_score set).
        cron(trigger_quality_gate, hour={8}, minute={45}),
        cron(trigger_metadata_gen, hour={10}, minute={30}),
        # Uploader only picks up APPROVED videos - the human review gate
        # is manual/unpaced, so this just checks once daily in the
        # evening (giving the day's review a chance to happen first) and
        # no-ops if nothing has been approved yet.
        cron(trigger_uploader, hour={20}, minute={0}),
        # analytics_collector/performance_analyzer are windowed on
        # Video.uploaded_at (+48h/+7d), not a fixed daily slot they must
        # hit precisely - one daily check each is enough to never miss a
        # window by more than a day.
        cron(trigger_analytics_collector, hour={21}, minute={0}),
        cron(trigger_performance_analyzer, hour={21}, minute={30}),
    ]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
