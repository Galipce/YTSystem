"""arq scheduler: runs cron jobs only, never queue-consumed job functions.

Cron jobs here don't do the work themselves — they enqueue a trigger job
onto each Phase 1 service's own queue (docs/decisions/0002-phase1-service-topology.md),
so scheduling stays centralized while each service's container does its
own thing in isolation.
"""

import logging
import uuid
from datetime import datetime, timedelta, timezone

import redis.asyncio as redis
from arq import cron
from arq.connections import RedisSettings
from sqlalchemy import func, select, update

from shared.concepts import concept_allows_revival
from shared.config import settings
from shared.db import get_session
from shared.models import Channel, StateTransition, Video, VideoState
from shared.notify import notify_telegram
from shared.queue import IDEA_CRON_HOURS, enqueue, production_hold, queue_depth, trigger_idea_gen_if_room
from shared.scorecard import send_if_due as send_scorecard_if_due
from shared import audio_backfill, channel_changes, fact_check

logger = logging.getLogger(__name__)

HEARTBEAT_KEY = "scheduler:heartbeat"


async def heartbeat(ctx) -> None:
    r = redis.Redis.from_url(settings.redis_url)
    try:
        await r.set(HEARTBEAT_KEY, datetime.now(timezone.utc).isoformat())
    finally:
        await r.aclose()


async def check_youtube_tokens(ctx) -> None:
    """Exercise every channel's refresh token and say so when one is dead.

    Each channel's OAuth consent screen is "In production" since spec 0007
    (BR-5), so a token no longer expires weekly - but it can still be
    revoked, or its OAuth client changed. Nothing used to check, so the
    failure surfaced only when a stage tried to use one - and the stages
    that use them are the last ones in the pipeline. On 2026-09-15
    delta_ledger and the Petrichor livestream had both been dead for some
    time before anyone noticed; the livestream had been off air.

    Deliberately a real token exchange rather than a stored expiry date.
    A token can be revoked, or the whole OAuth client can change, and
    neither shows up in a timestamp. One exchange per channel per day
    costs nothing and is the only answer that cannot be stale.
    """
    import httpx

    async with get_session() as session:
        channels = list((await session.execute(select(Channel))).scalars().all())

    dead = []
    async with httpx.AsyncClient(timeout=30) as client:
        for channel in channels:
            if not (channel.youtube_refresh_token and channel.youtube_client_id):
                continue
            try:
                response = await client.post(
                    "https://oauth2.googleapis.com/token",
                    data={
                        "client_id": channel.youtube_client_id,
                        "client_secret": channel.youtube_client_secret,
                        "refresh_token": channel.youtube_refresh_token,
                        "grant_type": "refresh_token",
                    },
                )
                if response.status_code != 200:
                    dead.append((channel.slug, response.text[:120]))
            except Exception as exc:
                dead.append((channel.slug, f"{type(exc).__name__}: {exc}"[:120]))

    if not dead:
        logger.info("token check: all %d channel token(s) still valid", len(channels))
        return

    for slug, detail in dead:
        logger.error("token check: %s cannot refresh its YouTube token - %s", slug, detail)

    # Spec 0026: renewal happens on the dashboard - link it when its address is configured.
    if settings.dashboard_public_url:
        where = settings.dashboard_public_url.rstrip("/") + "/youtube-connections"
    else:
        where = "the dashboard's YouTube connections page (/youtube-connections)"
    await notify_telegram(
        "🔑 YTSystem: "
        + ", ".join(slug for slug, _ in dead)
        + " cannot refresh their YouTube token. Uploads and analytics for "
        "those channels are stopped until it is renewed. Renew it here: "
        + where
        + " . The consent screen is in production, so this means the access was "
        "revoked or the OAuth client changed."
    )


async def _active_channels(session) -> list[Channel]:
    result = await session.execute(select(Channel).where(Channel.status == "active"))
    return list(result.scalars().all())


async def trigger_competitor_scout(ctx) -> None:
    async with get_session() as session:
        channels = await _active_channels(session)
    for channel in channels:
        await enqueue("scout_competitors", str(channel.id), queue_name="competitor_scout")


async def trigger_trend_collection(ctx) -> None:
    await enqueue("collect_trends", queue_name="trend_collector")


async def trigger_platform_watch(ctx) -> None:
    await enqueue("watch_platform", queue_name="platform_watcher")


async def trigger_niche_analysis(ctx) -> None:
    await enqueue("analyze_niches", queue_name="niche_analyzer")


async def trigger_report_build(ctx) -> None:
    await enqueue("build_report", queue_name="report_builder")


async def trigger_idea_gen(ctx) -> None:
    """6h-per-channel cadence ceiling, not the only trigger anymore -
    metadata_gen and quality_gate also call trigger_idea_gen_if_room
    directly the moment a slot frees up (video reaches PENDING_REVIEW or
    gets REJECTED), see shared/queue.py's docstring. This cron catches
    anything that immediate path missed (a crashed job, a channel that's
    had room the whole 6h) - same backstop role every other stage's cron
    plays alongside its own chaining."""
    async with get_session() as session:
        channels = await _active_channels(session)
    for channel in channels:
        await trigger_idea_gen_if_room(channel.id)


async def _trigger_per_channel(function_name: str, queue_name: str) -> None:
    """Enqueues one job per active channel instead of a single job total.
    Every content-production stage's job function takes no video_id - it
    just claims whatever claim_oldest_video (shared/db.py) finds next,
    which as of 2026-08-23 ranks fairly per channel via SKIP LOCKED. That
    fairness never got a chance to matter as long as each cron tick only
    ever enqueued ONE job: only one video (of however many channels had
    one ready) got processed per tick, no matter how many channels'
    worth of backlog was sitting there. Over-enqueuing is harmless -
    claim_oldest_video just returns None for a job with nothing left to
    claim.

    Found for real 2026-08-23: asset_gen's cron only fires 4x/day, a hard
    ceiling of ~4 videos/day regardless of channel count, while idea_gen
    produces one new video per channel every 6h - a 2nd channel already
    pushed real demand past that ceiling, and Delta Ledger's first-ever
    video sat unprocessed for hours as a direct result. This doesn't
    touch job_timeout or the underlying per-scene retry slowness - it's
    orthogonal throughput (how many videos get worked on at once), not
    latency (how long one video takes)."""
    async with get_session() as session:
        channels = await _active_channels(session)
    for _ in range(max(len(channels), 1)):
        await enqueue(function_name, queue_name=queue_name)


async def trigger_script_gen(ctx) -> None:
    await _trigger_per_channel("generate_script", "script_gen")


async def trigger_originality_gate(ctx) -> None:
    await _trigger_per_channel("check_originality", "originality_gate")


async def trigger_asset_gen(ctx) -> None:
    await _trigger_per_channel("generate_assets", "asset_gen")


async def trigger_assembler(ctx) -> None:
    await _trigger_per_channel("assemble_video", "assembler")


async def trigger_thumbnail_gen(ctx) -> None:
    await _trigger_per_channel("generate_thumbnail", "thumbnail_gen")


async def trigger_quality_gate(ctx) -> None:
    await _trigger_per_channel("check_quality", "quality_gate")


async def trigger_metadata_gen(ctx) -> None:
    await _trigger_per_channel("generate_metadata", "metadata_gen")


async def trigger_uploader(ctx) -> None:
    await enqueue("upload_video", queue_name="uploader")


# (video_state, extra_where, queue_name, function_name, stale_after_minutes)
# Mirrors each service's own "pick oldest eligible video" query (see the
# generator.py cited per row) - kept here only as a staleness check, never
# as the source of truth for eligibility.
# How many stale rows one self_heal tick may sweep per stage.
#
# Deliberately close to what a healthy cron tick already produces
# (_trigger_per_channel enqueues one job per active channel, so 2 today)
# rather than the stage's max_jobs. The point of the sweep is to stop a
# backlog being invisible, not to drain it in one burst: these stages
# call rate-limited third-party APIs, and the incident that exposed this
# bug started with ElevenLabs refusing TTS. Firing ten concurrent jobs at
# the API that just failed is how a stall becomes an outage.
#
# At 3 per tick and a tick every 10 minutes, even a large backlog clears
# within the hour, which is fast enough for a self-healing safety net.
STALE_SWEEP_CAP = 3

# A stale re-trigger is a bare "wake up and claim the oldest eligible
# video" job: it carries no arguments, so any one of them does exactly
# what all of them would. More pending than the stage can concurrently
# run is therefore pure waste.
#
# Found live 2026-09-07: this swept every stale video every 10 minutes
# and enqueued one job each, without ever looking at what was already
# queued. With 11 videos stuck in ASSETS_READY that is ~1,580 jobs a day
# against an assembler that consumes roughly 24 - the queue had reached
# 273 deep and jobs were starting 24 hours after being enqueued.
#
# Nothing was actually blocked (each job still claims the newest eligible
# work when it finally runs), but a 24-hour queue hides a real stall
# completely, which is the failure mode worth preventing.
#
# 4 covers the widest stage cap here with room to spare.
STALE_ENQUEUE_CEILING = 4


def _top_up_count(stale: int, pending: int) -> int:
    """How many wake-up jobs to add, given what is already waiting.

    Tops the queue up toward the backlog rather than re-adding the whole
    sweep each tick, and never goes negative when the queue is already
    deeper than the ceiling.
    """
    return max(0, min(stale, STALE_ENQUEUE_CEILING) - pending)


# How long a video may sit in a working state before the stranded sweep
# treats it as stuck. Well past the slowest stage (an assemble is ~30-60
# min, a VidPulse analysis 35-51) plus its claim grace, so a video that
# is merely busy is never touched.
STRANDED_AFTER_MINUTES = 180


def _owning_stage(video) -> tuple[str, str] | None:
    """The stage whose claim this video actually matches.

    Routing by state alone is not enough, and ASSEMBLED is why: the same
    state belongs to quality_gate while vidpulse_score is null, to
    thumbnail_gen while there is no thumbnail, and to metadata_gen once
    both exist and the metadata does not. Re-triggering the wrong one is
    a no-op that looks like work - which is exactly how seven finished
    videos sat for four days behind a sweep firing every ten minutes.

    None means no stage can claim it at all, which is a bug rather than a
    wait, and the caller repairs it.
    """
    if video.state == VideoState.IDEA:
        return ("script_gen", "generate_script")
    if video.state == VideoState.SCRIPTED:
        return ("originality_gate", "check_originality")
    if video.state == VideoState.ORIGINALITY_PASSED:
        # Spec 0030: the fact check stands before narration.
        if not fact_check.finished(video):
            return ("script_gen", "check_facts")
        return ("asset_gen", "generate_assets")
    if video.state == VideoState.ASSETS_READY:
        return ("assembler", "assemble_video")

    # ASSEMBLED, in the order the pipeline walks it.
    if video.vidpulse_score is None:
        return ("quality_gate", "check_quality")
    if video.thumbnail_path is None:
        return ("thumbnail_gen", "generate_thumbnail")
    if video.metadata_description is None:
        return ("metadata_gen", "generate_metadata")
    return None


async def _release_stranded(session, now: datetime) -> None:
    """Find videos in a working state that no stage can pick up, and make
    them claimable again.

    STALE_CHECKS re-triggers a stage using the same conditions that stage
    claims on, which means a video falling outside those conditions is
    invisible to the stage AND to the healer meant to rescue it. It waits
    forever and only a person notices.

    That is not hypothetical. On 2026-09-11 three videos sat in ASSEMBLED
    - rendered, thumbnailed, scored, every gate passed - because a
    coherence re-source had left `metadata_description` set, and
    metadata_gen claims on `metadata_description.is_(None)`. One had been
    waiting eleven hours. The underlying field bug is fixed in
    quality_gate, but the shape recurs whenever a claim condition and a
    healer condition drift apart, so this catches the shape rather than
    that one instance.

    Two things get a video moving again: releasing a claim whose worker
    died (the common case after a deploy), and re-enqueueing the stage
    that owns its state. Anything still stuck after that is reported, not
    silently retried - a video no stage wants is a real bug and should be
    seen.
    """
    stuck_before = now - timedelta(minutes=STRANDED_AFTER_MINUTES)
    working_states = [
        VideoState.IDEA,
        VideoState.SCRIPTED,
        VideoState.ORIGINALITY_PASSED,
        VideoState.ASSETS_READY,
        VideoState.ASSEMBLED,
    ]
    # Active channels only. A paused channel's videos are waiting on
    # purpose - claim_oldest_video filters on Channel.status, so no stage
    # can take them and nothing is wrong with that.
    #
    # Without this the sweep treats every one of them as stranded, every
    # ten minutes, forever: release the claim, re-trigger the stage, the
    # stage skips it because the channel is paused, repeat. Measured
    # 2026-09-17 after mind_patterns was paused to let delta_ledger
    # through - 179 warnings across 28 videos in three hours, and once
    # Telegram is configured that is 179 notifications saying nothing.
    rows = (await session.execute(
        select(Video)
        .join(Channel, Video.channel_id == Channel.id)
        .where(
            Channel.status == "active",
            Video.state.in_(working_states),
            Video.updated_at < stuck_before,
        )
    )).scalars().all()
    # Spec 0030: STALE_CHECKS starts the fact check again and its own message reports it.
    rows = [v for v in rows if not fact_check.pending(v)]
    if not rows:
        return

    for video in rows:
        waited = int((now - video.updated_at).total_seconds() / 60)
        if video.claimed_at is not None:
            video.claimed_at = None

        owner = _owning_stage(video)
        if owner is None:
            # Complete: scored, thumbnailed, and carrying metadata - so
            # every stage's claim excludes it and nothing can move it.
            #
            # This is the case the first version of the sweep got wrong.
            # It routed by state alone, saw ASSEMBLED and re-triggered
            # quality_gate, which claims on vidpulse_score being null and
            # therefore found nothing - every ten minutes, for four days,
            # while seven finished videos sat waiting. That is the same
            # mistake STALE_CHECKS makes, reproduced in the thing written
            # to catch it.
            #
            # The metadata is stale by definition here: it describes a cut
            # that a coherence re-source replaced, and its chapters are
            # timestamps into a video that no longer exists. Clearing it
            # both unblocks metadata_gen's claim and is the correct thing
            # to do with it.
            video.metadata_description = None
            video.metadata_chapters = None
            owner = ("metadata_gen", "generate_metadata")
            logger.warning(
                "self_heal: %s was complete but unclaimable for %d minutes - stale metadata "
                "cleared so metadata_gen can take it",
                video.id, waited,
            )

        queue_name, function_name = owner
        pending = await queue_depth(queue_name)
        if pending < STALE_ENQUEUE_CEILING:
            await enqueue(function_name, queue_name=queue_name)
        logger.warning(
            "self_heal: %s stranded in %s for %d minutes - claim released, %s re-triggered",
            video.id, video.state.value, waited, function_name,
        )

    await session.commit()
    await notify_telegram(
        f"⚠️ YTSystem: {len(rows)} video(s) sat in a working state for over "
        f"{STRANDED_AFTER_MINUTES} minutes and had to be un-stuck by the sweep. "
        "That usually means a claim condition and its healer have drifted apart - "
        "worth looking at which stage owns them."
    )


async def _alert_unchecked_facts(session, now: datetime) -> None:
    """Spec 0030: one Telegram message for a video whose facts could not be checked for 24 hours;
    it keeps waiting and is never let through."""
    rows = (await session.execute(
        select(Video)
        .join(Channel, Video.channel_id == Channel.id)
        .where(Channel.status == "active", Video.state == VideoState.ORIGINALITY_PASSED, Video.fact_check.is_not(None))
    )).scalars().all()
    for video in [v for v in rows if fact_check.alert_due(v, now)]:
        sent = await notify_telegram(
            f"⚠️ YTSystem: the facts of {video.title!r} could not be checked for 24 hours. It waits and is "
            f"tried again; nothing is recorded. Last problem: {video.fact_check.get('reason') or 'no run yet'}"
        )
        if not sent:
            continue  # the next sweep sends it
        # Read again under a lock: the check may have saved a result meanwhile.
        fresh = await session.get(Video, video.id, with_for_update=True, populate_existing=True)
        if fact_check.pending(fresh):
            fresh.fact_check = {**fresh.fact_check, "alerted": True}
        await session.commit()


STALE_CHECKS = [
    # 30: past script_gen's 26 min claim (CLAIM_GRACE_SECONDS, spec 0027), so a re-trigger after a
    # failed job can claim the video instead of only restarting the wait.
    (VideoState.IDEA, None, "script_gen", "generate_script", 30),  # services/script_gen/generator.py
    (
        VideoState.SCRIPTED,
        lambda: Video.originality_score.is_(None),
        "originality_gate",
        "check_originality",
        20,
    ),  # services/originality_gate/checker.py
    # Spec 0030. 20: past the check's 15 min claim. A failed run sets its own next try, which
    # check_due honours, so this re-triggers only a video that is due.
    (VideoState.ORIGINALITY_PASSED, fact_check.check_due, "script_gen", "check_facts", 20),  # services/script_gen/facts.py
    (VideoState.ORIGINALITY_PASSED, fact_check.narration_ready, "asset_gen", "generate_assets", 100),  # services/asset_gen/generator.py
    (VideoState.ASSETS_READY, None, "assembler", "assemble_video", 100),  # services/assembler/renderer.py
    (
        VideoState.ASSEMBLED,
        lambda: Video.thumbnail_path.is_(None),
        "thumbnail_gen",
        "generate_thumbnail",
        20,
    ),  # services/thumbnail_gen/generator.py
    (
        VideoState.ASSEMBLED,
        lambda: Video.vidpulse_score.is_(None),
        "quality_gate",
        "check_quality",
        100,
    ),  # services/quality_gate/generator.py - VidPulse analysis can run up to ~90min
    (
        VideoState.ASSEMBLED,
        lambda: (Video.thumbnail_path.is_not(None))
        & (Video.vidpulse_score.is_not(None))
        & (Video.metadata_description.is_(None)),
        "metadata_gen",
        "generate_metadata",
        20,
    ),  # services/metadata_gen/generator.py
]


# self_heal_pipeline's staleness re-trigger exists to survive a missed
# cron tick or one transient failure - it was never meant to paper over a
# *deterministic* bug that fails the same way every single time (found
# for real 2026-08-23: Delta Ledger's channel had no tts_voice_id
# configured, so every asset_gen attempt 404'd identically, and
# self_heal just kept dutifully re-triggering it for hours with nobody
# aware anything was wrong). 3 consecutive re-triggers with zero state
# progress is a strong enough signal to page a human instead of retrying
# forever in silence.
STALE_ALERT_THRESHOLD = 3

# A SCRIPTED video with an originality score set is one the gate blocked
# before spec 0011, when blocked scripts stayed SCRIPTED and this sweep
# rewrote the same idea up to twice. Since spec 0011 the gate rejects at once
# and starts the channel's next idea, so nothing new lands here. A row left
# over from before deploy is retired the same way - no rewrite (on
# 2026-12-08 both rewrites of a blocked idea failed again and cost four
# Claude requests) - and its own channel's next video is triggered. Before,
# the replacement idea was enqueued with no channel id.
async def _retry_blocked_script(session, now: datetime) -> None:
    result = await session.execute(
        select(Video.id, Video.channel_id, Video.originality_score, Video.concept_anchor)
        .where(
            Video.state == VideoState.SCRIPTED,
            Video.originality_score.is_not(None),
        )
        .order_by(Video.updated_at.asc())
        .limit(1)
    )
    row = result.first()
    if row is None:
        return
    video_id, channel_id, originality_score, concept_anchor = row
    video = await session.get(Video, video_id)
    logger.info(
        "self_heal: %s was blocked by originality_gate (score=%.1f) - retiring it, no rewrite (spec 0011)",
        video_id, originality_score,
    )
    session.add(
        StateTransition(
            id=uuid.uuid4(),
            video_id=video.id,
            from_state=VideoState.SCRIPTED,
            to_state=VideoState.REJECTED,
            reason=(
                f"self_heal: blocked by originality_gate (score={originality_score:.1f}, "
                f"concept_anchor {concept_anchor!r}) - retired without a rewrite (spec 0011); "
                f"the channel's next video starts under the production limits."
            ),
        )
    )
    video.state = VideoState.REJECTED
    await session.commit()
    await trigger_idea_gen_if_room(channel_id)


# How many coherence-rejected videos to revive per tick.
#
# 56 fully-rendered videos were discarded on edit_coherence before that
# became a re-source rather than a rejection (35 Mind Patterns, 21 Delta
# Ledger). Their scripts, narration audio and renders are all still on
# disk; only the visuals were wrong, and the check that should have
# caught them was down when they were built.
#
# Two per tick, hourly. The stages behind this are the bottleneck -
# assembler and quality_gate both run one job at a time - so reviving the
# backlog all at once would only build a queue that starves whatever new
# video the channel actually wants today. Slow is the point.
# Must match services/quality_gate's own budget: reviving a video the
# gate will reject on sight is the loop this exists to avoid.
# The gate's own budget, read from the same setting so the two can
# never drift - a revival that hands back a video the gate will not
# re-source is just a re-render for nothing.
COHERENCE_RESOURCE_ATTEMPTS = settings.coherence_resource_attempts

COHERENCE_REVIVE_PER_TICK = 2
REVIVAL_REFUSED = "coherence revival refused:"  # spec 0013 - never a candidate again


async def revive_coherence_rejects(ctx) -> None:
    """Feed old edit_coherence rejections back in for fresh visuals.

    Only ever picks videos rejected for coherence alone - a low pulse
    score or too much AI imagery is not fixed by re-sourcing scenes, and
    those stay rejected. Oldest first, so the backlog drains in order
    rather than the same few rows being retried.

    Spec 0011 (review round 1, M-1): an idea job that has passed its hold
    check but is still waiting for Claude has no row yet, so production_hold
    alone would let a revival join it as a second video in production. arq
    keeps a job in its queue until the job finishes, so a non-empty idea_gen
    queue covers queued and running jobs alike: skip this tick then.
    """
    if await queue_depth("idea_gen") > 0:
        logger.info("scheduler: revival skipped - an idea job is queued or running (spec 0011)")
        return
    async with get_session() as session:
        rows = (await session.execute(
            select(Video)
            .join(StateTransition, StateTransition.video_id == Video.id)
            .join(Channel, Channel.id == Video.channel_id)
            .where(
                Video.state == VideoState.REJECTED,
                Video.assets_manifest.isnot(None),
                StateTransition.to_state == VideoState.REJECTED,
                StateTransition.reason.like("%edit_coherence failed%"),
                # A paused channel means "do not spend the pipeline on
                # this" - and the stages behind here run one job at a
                # time, so reviving its backlog would take the slot from
                # the channel that is actually active.
                Channel.status == "active",
                Video.created_at >= datetime.fromisoformat(settings.coherence_revive_created_after),
                # Not a video that already spent its re-source attempts.
                #
                # Without this the revival is a loop with a guaranteed
                # end: quality_gate rejects outright once the budget is
                # gone, so the video comes back, renders for ~68 minutes,
                # waits 40-90 more for VidPulse, and is rejected again on
                # the same verdict. Seen on 2026-09-06/07 - one video went
                # round three times in twelve hours while eleven others
                # queued behind it.
                ~Video.id.in_(
                    select(StateTransition.video_id)
                    .where(StateTransition.reason.like("coherence retry%"))
                    .group_by(StateTransition.video_id)
                    .having(func.count() >= COHERENCE_RESOURCE_ATTEMPTS)
                ),
                # Spec 0013 (review round 2, M-1): a video whose concept failed the check is
                # marked once and never picked again - left as a candidate it would stay among
                # the oldest and use up the per-tick limit every hour, on every channel.
                ~Video.id.in_(
                    select(StateTransition.video_id).where(StateTransition.reason.like(f"{REVIVAL_REFUSED}%"))
                ),
            )
            .order_by(Video.updated_at.asc())
            .limit(COHERENCE_REVIVE_PER_TICK)
        )).scalars().unique().all()

        # Spec 0011, requirement 1: a revival puts a video back into
        # production, so it waits like any new video - only for a channel
        # with room, and at most one per channel per tick.
        revived = []
        for video in rows:
            if any(v.channel_id == video.channel_id for v in revived):
                continue
            if await production_hold(session, video.channel_id) is not None:
                continue
            # Spec 0013 (review round 1, H-1): its concept may have been taken by a newer
            # video since it was rejected, or never have been on the list.
            if not await concept_allows_revival(session, video):
                logger.info("scheduler: revival refused for %s - concept %r used or not on the list",
                            video.id, video.concept_anchor)
                session.add(StateTransition(
                    id=uuid.uuid4(), video_id=video.id, from_state=VideoState.REJECTED,
                    to_state=VideoState.REJECTED,
                    reason=f"{REVIVAL_REFUSED} concept {video.concept_anchor!r} is used or not on the trusted list (spec 0013)",
                ))
                continue
            revived.append(video)
            video.state = VideoState.ORIGINALITY_PASSED
            video.vidpulse_score = None
            video.edit_coherence_passed = None
            video.video_path = None
            video.claimed_at = None
            session.add(
                StateTransition(
                    id=uuid.uuid4(),
                    video_id=video.id,
                    from_state=VideoState.REJECTED,
                    to_state=VideoState.ORIGINALITY_PASSED,
                    reason=(
                        "coherence retry: revived from the backlog rejected before "
                        "edit_coherence became a re-source. Visuals are re-picked with the "
                        "relevance check working; narration audio is reused from the manifest."
                    ),
                )
            )
        await session.commit()

    if revived:
        logger.info("scheduler: revived %d coherence-rejected video(s) for re-sourcing", len(revived))
        for _ in revived:
            await enqueue("generate_assets", queue_name="asset_gen")


async def self_heal_pipeline(ctx) -> None:
    """Cron scheduling here is best-effort: found in production (this VPS
    is shared with other projects) that individual arq cron ticks
    sometimes just silently don't fire - no error, no crash, the exact
    scheduled second passes with nothing enqueued. Every downstream
    trigger has been observed to miss roughly half its slots, which
    without this would leave a video stuck in one state for up to 6
    hours or indefinitely (a missed tick is never retried on its own).

    trigger_idea_gen was assumed immune to this ("has so far always
    fired reliably") and deliberately excluded below - proven wrong in
    production (2026-08-14 18:00 -> 2026-08-16: zero new videos, while
    this very cron's own heartbeat/self_heal ticks kept firing the whole
    time on schedule). It doesn't "pick an eligible video" like every
    other stage, so it needs its own check: re-trigger it if the most
    recently created video is older than one cadence + slack.

    Per-channel, not one global "latest video created anywhere" check
    (found live 2026-08-22, multi-channel rollout): a healthy channel
    producing videos on schedule would otherwise mask a second channel's
    idea_gen silently dying - the exact failure class this docstring
    already describes, just per-channel instead of system-wide.

    Spec 0011: that per-channel idea check is now the sweep at the end of
    this function - every active channel, every tick, through
    trigger_idea_gen_if_room's limits. The old "no new video for 6.5 h"
    check here is gone: it was a second trigger in the same tick.
    """
    now = datetime.now(timezone.utc)
    async with get_session() as session:
        for state, extra_where, queue_name, function_name, stale_minutes in STALE_CHECKS:
            conditions = [Video.state == state]
            if extra_where is not None:
                conditions.append(extra_where())
            # Ordered by updated_at, NOT created_at, and counting every
            # stale row rather than looking at one. Both matter, and the
            # old form got each wrong (found live 2026-08-28):
            #
            # Picking the oldest-CREATED row meant a single fresh video at
            # the head of the queue hid the whole backlog behind it - the
            # row examined had been updated 80 minutes ago, so nothing was
            # stale, while seven videos behind it had been sitting in
            # ORIGINALITY_PASSED for 138-556 minutes after an ElevenLabs
            # outage killed their jobs. self_heal ran every 10 minutes the
            # entire time and never logged a single re-trigger.
            #
            # And healing one video per tick would drain that backlog at
            # 10 minutes each anyway. claim_oldest_video is safe for
            # concurrent claims, so enqueue one job per stale video (up to
            # the stage's own cap) and let the backlog clear in one pass.
            stale_before = now - timedelta(minutes=stale_minutes)
            result = await session.execute(
                select(Video.id, Video.updated_at, Video.stale_retrigger_count, Video.stale_retrigger_state)
                .where(*conditions)
                .order_by(Video.updated_at.asc())
                .limit(STALE_SWEEP_CAP)
            )
            rows = result.all()
            stale_rows = [r for r in rows if r[1] < stale_before]
            if not stale_rows:
                continue
            video_id, updated_at, retrigger_count, retrigger_state = stale_rows[0]
            # A state change resets the count naturally: retrigger_state
            # still holds whatever state this row was LAST found stale
            # in, so it won't match `state` here once the video has
            # actually moved on to a new stage.
            new_count = retrigger_count + 1 if retrigger_state == state else 1
            await session.execute(
                update(Video)
                .where(Video.id == video_id)
                .values(stale_retrigger_count=new_count, stale_retrigger_state=state)
            )
            await session.commit()
            logger.info(
                "self_heal: %d video(s) stuck in %s longer than %dmin "
                "(oldest %s, retrigger #%d), re-triggering %s",
                len(stale_rows),
                state.value,
                stale_minutes,
                video_id,
                new_count,
                function_name,
            )
            # The fact check has its own single message after 24 hours (spec 0030).
            if new_count >= STALE_ALERT_THRESHOLD and function_name != "check_facts":
                await notify_telegram(
                    f"YTSystem self-heal: video {video_id} stuck in {state.value} for "
                    f"{new_count} consecutive retries ({function_name}). This is past "
                    f"the point where a transient failure explains it - likely a real "
                    f"bug (e.g. missing channel config), check the {function_name} logs."
                )
            pending = await queue_depth(queue_name)
            for _ in range(_top_up_count(len(stale_rows), pending)):
                await enqueue(function_name, queue_name=queue_name)

        await _retry_blocked_script(session, now)
        await _release_stranded(session, now)
        await _alert_unchecked_facts(session, now)

    # Start every active channel's next video when it has room, every tick
    # (spec 0011). The event points (a video reaching review, a gate or the
    # owner rejecting one) start the next at once; this sweep covers the
    # holds that end without an event in the pipeline - a new UTC day, an
    # upload, a reject that found the day full - within ten minutes, and
    # logs each daily or waiting hold (requirement 7). Measured 2026-09-11:
    # without a sweep a channel with room could sit idle for a day.
    async with get_session() as session:
        channels = await _active_channels(session)
    for channel in channels:
        queued = await trigger_idea_gen_if_room(channel.id)
        if queued:
            logger.info("self_heal: started %s's next video (spec 0011 limits allow it)", channel.slug)


async def remind_related_videos(ctx, now: datetime | None = None) -> int:
    """Spec 0015, requirement 5: once a Short is public (its own publish time
    passed, so its long-form is public too), one Telegram reminder to set
    YouTube's "Related video" on it in Studio - the Data API has no field for
    it. Only Shorts uploaded since deploy carry related_video; a send that
    fails stays 'pending' and is tried again on the next hourly tick."""
    now = now or datetime.now(timezone.utc)
    async with get_session() as session:
        due = (await session.execute(
            select(Video)
            .where(
                Video.related_video == "pending",
                Video.shorts_scheduled_publish_at <= now,
                Video.youtube_video_id.is_not(None),
                Video.scheduled_publish_at <= now,  # its long-form is public too (review r1, L-1)
            )
            .order_by(Video.shorts_scheduled_publish_at.asc())
        )).scalars().all()
        sent = 0
        for video in due:
            ok = await notify_telegram(
                f"🔗 YTSystem: the Short of {video.title!r} is public - set its Related video in Studio: "
                f"https://studio.youtube.com/video/{video.shorts_youtube_video_id}/edit -> "
                f"https://youtube.com/watch?v={video.youtube_video_id} (then mark it on /related-videos)"
            )
            if not ok:
                logger.warning("scheduler: Related-video reminder for %s not sent - retried next hour", video.id)
                continue
            # Only a row still 'pending': the owner may have marked it set during the send (review r1, I-3).
            await session.execute(
                update(Video)
                .where(Video.id == video.id, Video.related_video == "pending")
                .values(related_video="reminded")
                .execution_options(synchronize_session=False)
            )
            sent += 1
            await session.commit()
    return sent


async def send_scorecard(ctx) -> None:
    """Spec 0021: the distribution scorecard. Daily at 06:00 UTC (09:00 Istanbul) - it sends the
    last completed window week once, so a Monday that failed goes out the next day (AC-8).
    shared.scorecard alerts on its own failures; this guard only keeps a surprise from reaching
    the cron loop - no production stage depends on it."""
    try:
        await send_scorecard_if_due()
    except Exception:
        logger.exception("scheduler: scorecard run failed - tried again tomorrow")


async def run_audio_backfill(ctx) -> None:
    """Spec 0024 (Requirement 9): English audio language on every existing video, at most 100
    per channel per day and never below the 7,000-unit floor (shared/audio_backfill.py). A
    failure is logged and tried again tomorrow - no production stage depends on it."""
    try:
        await audio_backfill.run()
    except Exception:
        logger.exception("scheduler: audio backfill failed - tried again tomorrow")


async def apply_channel_changes(ctx) -> None:
    """Spec 0024 (Requirement 12): applies an owner-approved channel-change list, within the
    quota floor; a list that did not finish resumes here the next day."""
    try:
        await channel_changes.apply_approved()
    except Exception:
        logger.exception("scheduler: channel changes failed - tried again tomorrow")


async def trigger_analytics_collector(ctx) -> None:
    await enqueue("collect_analytics", queue_name="analytics_collector")


async def trigger_performance_analyzer(ctx) -> None:
    await enqueue("analyze_performance", queue_name="performance_analyzer")


class WorkerSettings:
    # Cron jobs land on the worker's own queue, and this one must not be
    # arq's default.
    #
    # Found live 2026-09-07: the leftover M0 `worker` container (a single
    # `noop`, now deleted) also listened on the default queue, so it
    # raced the scheduler for every cron tick and won a good share of
    # them - and having no such function registered, it logged
    # "function 'cron:heartbeat' not found" and dropped the job. Measured
    # over 25 minutes: 6 ticks swallowed against 2 run, self_heal_pipeline
    # among them.
    #
    # That is the concrete cause of the "roughly half the cron ticks
    # sometimes silently do not fire" behaviour this repo's comments have
    # been working around for weeks. A dedicated queue means only this
    # worker can ever take them, whatever else is later pointed at redis.
    queue_name = "scheduler"

    cron_jobs = [
        cron(heartbeat, minute=set(range(0, 60, 5))),
        cron(remind_related_videos, minute={20}),  # spec 0015: hourly
        # Runs early (well before idea_gen's 6:00 slot) since its analysis
        # phase can take up to ~90 minutes on VidPulse's CPU-only pipeline.
        cron(trigger_competitor_scout, hour={2}, minute={0}),
        cron(trigger_trend_collection, hour={3}, minute={0}),
        cron(trigger_platform_watch, hour={3, 15}, minute={15}),
        # Weekly (Mondays), not daily - explicit user direction 2026-08-26
        # after this job was traced as the reason a real Shorts upload was
        # refused. It burns ~3,600 units per run (36 search.list calls at
        # 100 each: 6 categories x 6 geos), over a third of one channel's
        # entire 10,000/day budget, and it charges all of it to
        # get_default_channel - the oldest channel, Mind Patterns - which
        # is channel-agnostic research eating one specific channel's
        # upload budget. Niche scores move on a scale of weeks anyway;
        # daily recomputation was buying churn, not signal.
        cron(trigger_niche_analysis, weekday={0}, hour={4}, minute={0}),
        cron(trigger_report_build, weekday={0}, hour={5}, minute={0}),
        # Production chain now runs every 6 hours (4 videos/day starts)
        # instead of once daily - each stage keeps the same offset
        # pattern as before, just repeated at 00/06/12/18 instead of a
        # single 06:00 slot. Every stage still just "picks the oldest
        # eligible video," so a slower cycle (e.g. quality_gate's VidPulse
        # wait running long) never causes overlap - worst case a later
        # stage simply finds nothing ready yet and no-ops that tick.
        cron(trigger_idea_gen, hour=set(IDEA_CRON_HOURS), minute=0),  # shared.queue.next_idea_slot reads the same hours (spec 0013)
        cron(trigger_script_gen, hour={0, 6, 12, 18}, minute=30),
        cron(trigger_originality_gate, hour={1, 7, 13, 19}, minute=0),
        cron(trigger_asset_gen, hour={1, 7, 13, 19}, minute=30),
        cron(trigger_assembler, hour={2, 8, 14, 20}, minute=0),
        cron(trigger_thumbnail_gen, hour={2, 8, 14, 20}, minute=30),
        # VidPulse's real analysis can take up to ~90 minutes - starts
        # right after assembler/thumbnail_gen so it's had time to finish
        # before metadata_gen's slot (which now requires vidpulse_score set).
        cron(trigger_quality_gate, hour={2, 8, 14, 20}, minute=45),
        cron(trigger_metadata_gen, hour={4, 10, 16, 22}, minute=30),
        # Uploading is manual-only now (dashboard /videos page button) -
        # per explicit user direction, production keeps running on its own
        # cadence but nothing goes to YouTube without a human clicking
        # "Upload" for that specific video. No uploader cron here anymore.
        # analytics_collector/performance_analyzer are windowed on
        # the publish slot (+48h/+7d), not a fixed daily slot they must
        # hit precisely - one daily check each is enough to never miss a
        # window by more than a day.
        # Daily, and early: a dead token stops uploads and analytics,
        # and the renewal is a manual browser step the owner has to do.
        cron(check_youtube_tokens, hour={7}, minute={0}),
        cron(send_scorecard, hour={6}, minute={0}),  # spec 0021: 09:00 Istanbul, sends once per week
        cron(run_audio_backfill, hour={11}, minute={0}),  # spec 0024: until every video declares English
        cron(apply_channel_changes, hour={11}, minute={30}),  # spec 0024: an approved list, resumed daily
        cron(trigger_analytics_collector, hour={21}, minute={0}),
        cron(trigger_performance_analyzer, hour={21}, minute={30}),
        # Catch-up sweep for missed/crashed cron ticks - see self_heal_pipeline's
        # own docstring. Every 10 minutes, all hours.
        cron(self_heal_pipeline, minute=set(range(0, 60, 10))),
        cron(revive_coherence_rejects, minute={5}),
    ]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
