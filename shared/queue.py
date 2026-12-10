import logging
from datetime import datetime, timedelta, timezone

from arq import create_pool
from arq.connections import ArqRedis, RedisSettings
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.sql.expression import ColumnExpressionArgument

from shared.config import settings

logger = logging.getLogger(__name__)


def redis_settings() -> RedisSettings:
    return RedisSettings.from_dsn(settings.redis_url)


async def get_arq_pool() -> ArqRedis:
    return await create_pool(redis_settings())


async def enqueue(function_name: str, *args, queue_name: str | None = None, **kwargs):
    """Enqueue a job. `queue_name` routes it to a dedicated per-service queue
    (see docs/decisions/0002-phase1-service-topology.md) instead of arq's default
    queue; only a worker whose WorkerSettings.queue_name matches will run it.
    """
    pool = await get_arq_pool()
    try:
        return await pool.enqueue_job(function_name, *args, _queue_name=queue_name, **kwargs)
    finally:
        await pool.close()


async def queue_depth(queue_name: str) -> int:
    """How many jobs are already waiting on a service's queue.

    arq keeps a queue as a sorted set keyed by the queue name, so this is
    the pending count - jobs enqueued and not yet picked up.
    """
    pool = await get_arq_pool()
    try:
        return int(await pool.zcard(queue_name))
    finally:
        await pool.close()


async def enqueue_up_to(function_name: str, queue_name: str, max_concurrent: int, *conditions: ColumnExpressionArgument) -> int:
    """Enqueues one job per currently-eligible video, capped at
    max_concurrent - not a flat single enqueue. Chaining a stage's
    trigger off the *previous* stage's completion (see e.g.
    services/assembler/renderer.py) naturally fires once per video, which
    only ever gets ONE job running at a time even when several videos are
    independently sitting eligible for the same next stage - the fix
    isn't "trigger more often", it's "when triggering, sweep up whatever
    backlog is actually waiting" (claim_oldest_video, shared/db.py, is
    already safe for the resulting concurrent claims).

    max_concurrent is a capacity cap, not a backlog estimate - deliberately
    NOT the same number for every stage. Found live 2026-08-24: this VPS's
    6 cores are already oversubscribed (load average ~15) by two *other*
    tenants on the shared box (a livestream service + VidPulse's own
    worker, ~650% combined CPU), not by YTSystem's own services (each
    under 5% CPU). CPU-heavy stages here - assembler (ffmpeg) and
    quality_gate (triggers VidPulse's own CPU-bound analysis) - get a low
    cap so they don't pile onto an already-saturated CPU pool; I/O-bound
    stages (LLM/API calls, not local compute) can fan out further without
    that same risk.
    """
    from shared.db import get_session
    from shared.models import Video  # local import: shared.models imports shared.db's Base

    async with get_session() as session:
        count = await session.scalar(select(func.count()).select_from(Video).where(*conditions))
    dispatched = min(count or 0, max_concurrent)
    for _ in range(dispatched):
        await enqueue(function_name, queue_name=queue_name)
    return dispatched


# Spec 0011: the states in which a video still uses its channel's automated
# production. PENDING_REVIEW and later belong to the owner (or are dead).
IN_PRODUCTION_STATES = (
    "IDEA",
    "SCRIPTED",
    "ORIGINALITY_PASSED",
    "ASSETS_READY",
    "ASSEMBLED",
    "METADATA_READY",
)


def utc_midnight(now: datetime) -> datetime:
    now = now.astimezone(timezone.utc)
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


# scheduler/main.py runs the idea cron at these UTC hours; a channel whose ideas were refused
# twice waits for the next one (spec 0013, requirement 3).
IDEA_CRON_HOURS = (0, 6, 12, 18)
# Requirement 4: below this many unused concepts the owner hears about it, once a UTC day.
CONCEPTS_LOW = 10


def next_idea_slot(now: datetime) -> datetime:
    """The next idea cron slot strictly after `now`."""
    midnight = utc_midnight(now)
    for hour in IDEA_CRON_HOURS:
        slot = midnight + timedelta(hours=hour)
        if slot > now:
            return slot
    return midnight + timedelta(days=1, hours=IDEA_CRON_HOURS[0])


async def _concept_hold(session, channel, now: datetime) -> str | None:
    """Spec 0013: the wait after two refused ideas, then "no unused concept left". Neither
    spends a Claude request. The wait also holds a channel without a concept list whose ideas were
    refused twice for a recent main actor (spec 0017); only "no unused concept left" needs the list."""
    from shared.concepts import unused_concepts

    until = channel.idea_refused_until
    if until is not None:
        if until.tzinfo is None:  # sqlite hands timestamps back naive
            until = until.replace(tzinfo=timezone.utc)
        if now < until:
            return f"ideas refused twice: waits until {until:%Y-%m-%d %H:%M} UTC"
    unused = await unused_concepts(session, channel.id, channel.slug)
    if unused is not None and not unused:
        return "no unused concept left"
    return None


async def alert_if_concepts_low(session, channel_id, now: datetime | None = None) -> bool:
    """Requirement 4: one Telegram alert per UTC day while fewer than CONCEPTS_LOW unused
    concepts remain. The day is kept in Postgres, so a restart never sends a second one.
    Returns whether an alert went out."""
    from shared.concepts import unused_concepts
    from shared.models import Channel
    from shared.notify import notify_telegram

    now = now or datetime.now(timezone.utc)
    channel = await session.get(Channel, channel_id)
    if channel is None or channel.status != "active":
        return False
    unused = await unused_concepts(session, channel.id, channel.slug)
    if unused is None or len(unused) >= CONCEPTS_LOW:
        return False
    today = utc_midnight(now).date()
    # Review round 1, L-1: triggers run in several processes at once - claim the day with one
    # conditional UPDATE and alert only when this call changed the row.
    claimed = await session.execute(
        update(Channel)
        .where(
            Channel.id == channel.id,
            or_(Channel.concept_low_alert_on.is_(None), Channel.concept_low_alert_on != today),
        )
        .values(concept_low_alert_on=today)
        .execution_options(synchronize_session=False)
    )
    await session.commit()
    if claimed.rowcount != 1:
        return False
    await notify_telegram(
        f"⚠️ YTSystem {channel.slug}: {len(unused)} unused concepts left in the trusted list"
        + (" - idea generation holds until the list is extended" if not unused else "")
    )
    return True


async def production_hold(session, channel_id, now: datetime | None = None) -> str | None:
    """Why this channel may not start a video now, or None when it may (spec 0011).

    Checked in order:
    1. a video already in production (requirement 1, one at a time);
    2. the daily limit: distinct videos that reached PENDING_REVIEW since
       00:00 UTC, whatever happened to them afterwards (requirement 3);
    3. the waiting limit: videos in review, or approved and not uploaded
       (requirement 4) - an approved video whose metadata is blocked is left
       out: the uploader never claims it, so it can never stop waiting
       (review round 1, M-2);
    4. spec 0015, channels with a publishing calendar: long-form videos already on
       YouTube whose publish time is still ahead - at settings.scheduled_ahead_limit
       (about a week of slots) nothing new starts;
    5. spec 0013, channels with a concept list: the wait after two refused ideas, then
       "no unused concept left" (_concept_hold).

    A channel that is not active (paused, placeholder) is always held
    (requirement 1, review round 1, M-3): an owner reject on a paused
    channel must not spend a Claude request on an idea nothing will build.
    """
    from shared.models import Channel, StateTransition, Video, VideoState

    now = now or datetime.now(timezone.utc)
    channel = await session.get(Channel, channel_id)
    status = channel.status if channel is not None else None
    if status != "active":
        return f"channel not active ({status or 'unknown'})"
    in_production = await session.scalar(
        select(func.count()).select_from(Video).where(
            Video.channel_id == channel_id,
            Video.state.in_([VideoState(s) for s in IN_PRODUCTION_STATES]),
        )
    )
    if (in_production or 0) >= settings.production_in_flight_limit:
        return "in production"

    reviewed_today = await session.scalar(
        select(func.count(func.distinct(StateTransition.video_id)))
        .select_from(StateTransition)
        .join(Video, Video.id == StateTransition.video_id)
        .where(
            Video.channel_id == channel_id,
            StateTransition.to_state == VideoState.PENDING_REVIEW,
            StateTransition.created_at >= utc_midnight(now),
        )
    )
    if (reviewed_today or 0) >= settings.daily_review_limit:
        return f"daily limit: {reviewed_today} reached review today (UTC), limit {settings.daily_review_limit}"

    waiting = await session.scalar(
        select(func.count()).select_from(Video).where(
            Video.channel_id == channel_id,
            or_(
                Video.state == VideoState.PENDING_REVIEW,
                and_(
                    Video.state == VideoState.APPROVED,
                    or_(
                        Video.metadata_validation.is_(None),
                        Video.metadata_validation["status"].as_string() != "blocked",
                    ),
                ),
            ),
        )
    )
    if (waiting or 0) >= settings.waiting_review_limit:
        return f"waiting limit: {waiting} waiting for the owner, limit {settings.waiting_review_limit}"

    from shared.calendar import load_calendar

    if load_calendar(channel.slug) is not None:
        ahead = await session.scalar(
            select(func.count()).select_from(Video).where(
                Video.channel_id == channel_id,
                Video.youtube_video_id.is_not(None),
                Video.scheduled_publish_at > now,
            )
        )
        if (ahead or 0) >= settings.scheduled_ahead_limit:
            return (f"scheduled ahead: {ahead} long-form videos not yet public, "
                    f"limit {settings.scheduled_ahead_limit}")
    return await _concept_hold(session, channel, now)


async def trigger_idea_gen_if_room(channel_id, now: datetime | None = None) -> int:
    """Queues this channel's next idea when production_hold allows it; returns
    how many it queued (0 or 1). Every path that starts a video comes through
    here: the 10-minute self-heal sweep, idea_gen's cron backstop, a video
    reaching review, and every gate or owner rejection (spec 0011).

    A daily or waiting hold is logged with the channel and the limit
    (requirement 7); "in production" is the normal case and stays silent,
    since the sweep runs every ten minutes against every channel.

    Replaced 2026-12-08: the 2026-09-11 rule "keep 5 in flight per channel,
    always" filled every free slot at once - on 2026-12-08 that created five
    ideas in the same minute, which then queued 8-10 h at asset_gen.
    """
    from shared.db import get_session
    from shared.models import Channel

    async with get_session() as session:
        hold = await production_hold(session, channel_id, now)
        await alert_if_concepts_low(session, channel_id, now)
        if hold is not None:
            if hold != "in production":
                slug = await session.scalar(select(Channel.slug).where(Channel.id == channel_id))
                logger.info("idea_gen held: channel=%s %s", slug or channel_id, hold)
            return 0
    await enqueue("generate_idea", str(channel_id), queue_name="idea_gen")
    return 1
