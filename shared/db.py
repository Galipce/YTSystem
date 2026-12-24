import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.sql import func
from sqlalchemy.sql.expression import ColumnExpressionArgument

from shared.config import settings

engine = create_async_engine(settings.database_url, pool_pre_ping=True)
async_session_factory = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


@asynccontextmanager
async def get_session() -> AsyncIterator[AsyncSession]:
    async with async_session_factory() as session:
        yield session


async def claim_oldest_video(
    session: AsyncSession, *conditions: ColumnExpressionArgument, grace_seconds: int = 120
) -> uuid.UUID | None:
    """Every pipeline stage picks its "oldest eligible video" the same
    way; this makes that pick atomic instead of a plain SELECT. Found for
    real: firing a stage's trigger more than once in quick succession
    (three manual check_quality enqueues landed in the same worker burst)
    let all of them pick the *same* video before any had written back,
    running three full VidPulse analyses on it. FOR UPDATE SKIP LOCKED
    makes genuinely simultaneous pickers skip a row someone else already
    has; bumping updated_at here - not only at the job's eventual final
    write - also restarts self_heal_pipeline's staleness window from the
    moment work actually began, so it won't mistake a slow-but-healthy
    in-flight job for a stuck one and re-trigger it.

    Channel-fair since 2026-08-23: ranks each channel's own eligible
    videos oldest-first, then picks by that per-channel rank across
    channels - every channel's 1st-in-line video outranks any other
    channel's 2nd-in-line one, created_at only breaks ties within the
    same rank. Plain oldest-overall ordering let a channel with a deeper
    backlog silently starve a newer/quieter channel indefinitely - found
    for real: Delta Ledger's first-ever video sat behind 3 older Mind
    Patterns videos in asset_gen for hours, purely because Mind Patterns
    happened to have produced more backlog first, nothing to do with
    Delta Ledger's video itself being any less ready.

    Postgres won't allow FOR UPDATE together with a window-function query
    (needed for the per-channel rank), so this is two steps: rank
    candidates first with a plain SELECT (no lock), then try to lock them
    in rank order, falling through to the next candidate if a concurrent
    claimer already grabbed the one in front. candidate_limit is
    generous relative to the rare burst-concurrency this guards against
    (see the FOR UPDATE SKIP LOCKED paragraph above) - it's not meant to
    cap how many channels/videos are actually eligible.

    grace_seconds excludes anything claimed within that window from the
    candidate ranking entirely - required now that per-channel fan-out
    (scheduler/main.py's _trigger_per_channel, 2026-08-23) can enqueue
    several jobs for the same stage within the same second. Video.state
    doesn't change until a job's eventual final write, which for a slow
    stage is minutes to hours away, so a second job dispatched moments
    after the first would otherwise see the just-claimed video as still
    fully matching `*conditions` and happily re-claim it the instant the
    first job's brief FOR UPDATE lock released (that lock was
    deliberately never held across the caller's slow work - see the
    docstring above and generator.py's own "no DB session/transaction
    open" comment - so it was never actually protecting against this).

    Ranked and excluded against Video.claimed_at, NOT Video.updated_at
    (that was the original 2026-08-23 design, changed 2026-08-25 after
    finding it broke the very immediate-chaining it was meant to
    coexist with - see Video.claimed_at's own docstring in shared/
    models.py for the full incident). updated_at gets bumped by onupdate
    on every ordinary write, including a stage's own final "I'm done"
    commit - using it here meant that commit's own updated_at bump
    looked, to the very next stage's immediate claim, identical to "a
    same-stage claim just happened, might still be in flight," so every
    chain trigger silently no-op'd on its first attempt regardless of
    stage speed. claimed_at is different: nothing but this function's
    own claim-grant UPDATE ever sets it, and a stage clears it back to
    None in the same commit that advances the video - so a freshly
    finished row reads as unclaimed immediately, while a row a job
    actually crashed on (never reaching that clearing write) still
    falls back to this same grace_seconds timeout as before.

    Found for real 2026-08-23 with the default 120s: two concurrently-
    enqueued generate_assets jobs, one claimed a video, the second sat
    for minutes doing nothing observable - a duplicate claim caught in
    time. But 120s is only long enough to cover a *burst* of near-
    simultaneous dispatches, not a slow stage's whole real runtime -
    found AGAIN for real 2026-08-24: a manually-dispatched quality_gate
    job re-claimed a video ~18 minutes into another quality_gate job's
    still-running attempt on the exact same row, because 120s had long
    since elapsed. Callers on a slow stage (asset_gen, assembler,
    quality_gate, script_gen since spec 0027 - anything that can legitimately run tens of minutes to
    hours) MUST pass a grace_seconds matching that stage's own realistic
    duration - reuse the same stale_minutes value already defined for
    that stage in scheduler/main.py's STALE_CHECKS (converted to
    seconds), don't invent a new number. The 120s default stays fine for
    fast stages (originality_gate, thumbnail_gen,
    metadata_gen) where it was never the wrong number, only for the slow
    ones. A false-negative window on a genuinely fresh, never-claimed
    video (delaying its first claim by up to grace_seconds) is an
    acceptable trade for not double-processing - that's why this stays
    well under each stage's own self_heal staleness threshold rather
    than matching it exactly, so self_heal is still the one deciding
    "this is actually stuck", not this grace window.

    Caller must import Video itself (avoids a shared.db <-> shared.models
    import cycle) and pass conditions exactly like `.where(*conditions)`;
    commits immediately so the row lock is held only for this pick, not
    across the caller's subsequent (possibly slow) work.
    """
    from shared.models import Channel, Video  # local import: shared.models imports shared.db's Base

    claim_cutoff = datetime.now(timezone.utc) - timedelta(seconds=grace_seconds)
    channel_rank = func.row_number().over(partition_by=Video.channel_id, order_by=Video.created_at.asc())
    ranked = (
        select(Video.id, channel_rank.label("channel_rank"))
        .join(Channel, Channel.id == Video.channel_id)
        # A paused channel spends no capacity at any stage.
        #
        # Pausing used to stop only new ideas: idea_gen reads
        # Channel.status, but every other stage claims by video state
        # alone, so a paused channel's existing videos kept taking the
        # render and quality-gate slots - both of which run one job at a
        # time. Found live 2026-09-07: two Mind Patterns videos from 5
        # and 8 August were occupying those slots while Delta Ledger, the
        # channel actually being worked on, queued behind them.
        .where(Channel.status == "active")
        .where(*conditions, (Video.claimed_at.is_(None)) | (Video.claimed_at < claim_cutoff))
        .order_by(channel_rank.asc(), Video.created_at.asc())
        .limit(20)
        .subquery()
    )
    candidate_ids = (await session.execute(select(ranked.c.id))).scalars().all()

    for video_id in candidate_ids:
        result = await session.execute(select(Video.id).where(Video.id == video_id).with_for_update(skip_locked=True))
        if result.first() is None:
            continue  # a concurrent claimer already has this one - try the next-ranked candidate
        await session.execute(update(Video).where(Video.id == video_id).values(updated_at=func.now(), claimed_at=func.now()))
        await session.commit()
        # Record it for shared/job_alert.py, so a stage that fails later
        # can name the video in its Telegram alert without every
        # generator having to thread the id through by hand. Local
        # import: shared.job_alert imports shared.db back for its own
        # lookup.
        from shared.job_alert import current_video_id

        current_video_id.set(video_id)
        return video_id
    return None


async def get_default_channel(session: AsyncSession) -> "Channel":
    """For services that are genuinely channel-agnostic in what they read/
    write (niche_analyzer, trend_collector, competitor_scout's discovery
    phase before PR2's per-channel rework lands) but still need *some*
    channel's credentials to call the YouTube API at all. Picks the
    longest-active channel - arbitrary but stable, and at today's n=1/2
    scale there's no real fairness concern to solve here."""
    from shared.models import Channel  # local import, same reason as claim_oldest_video's Video import

    result = await session.execute(
        select(Channel).where(Channel.status == "active").order_by(Channel.created_at.asc()).limit(1)
    )
    channel = result.scalar_one_or_none()
    if channel is None:
        raise RuntimeError("No active channel found in the channels table")
    return channel


async def get_channel(session: AsyncSession, channel_id: uuid.UUID) -> "Channel":
    """Resolves a channel row - call once right after claim_oldest_video
    (or wherever else a Video is loaded), before any channel-specific work
    (YouTube API calls, config/prompt file selection). `YouTubeClient(channel)`
    is the constructor call every caller then makes directly - no separate
    factory wrapper needed on top of it."""
    from shared.models import Channel  # local import, same reason as claim_oldest_video's Video import

    channel = await session.get(Channel, channel_id)
    if channel is None:
        raise RuntimeError(f"channel_id={channel_id} has no channels row")
    return channel
