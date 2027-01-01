"""Uploads one APPROVED video to YouTube: real resumable upload via the
Data API, custom thumbnail, and the metadata metadata_gen already
produced (first title variant, description + real chapter timestamps
formatted into YouTube's auto-chapter text convention, tags, and the
AI-disclosure flag).

Privacy: uploads private + a real scheduled publishAt, not unlisted-
forever-until-someone-remembers-Studio (the original policy, CLAUDE.md
2026-08-04). Found for real: a video sat unlisted for 2 days before
being manually published - and per YouTube's own YPP eligibility rules,
unlisted watch time never counts toward Partner Program hours, so every
one of those unlisted hours was wasted. The human approval gate this
was meant to protect (PENDING_REVIEW -> APPROVED) is untouched - only
the *next* manual step (Studio -> flip to public) is what's now
automatic.

Scheduling (2026-08-23): each channel gets its own daily 7pm-ET publish
queue rather than a fixed few-hours-from-now delay - see
`_next_publish_at`. This keeps a channel's uploads landing one per day
at a consistent time even when several get approved/uploaded in a
cluster, instead of them all going live within the same afternoon.

`upload_video_by_id`/`upload_shorts_by_id` are the reusable per-video
primitives - both the arq job (`run_uploader`, picks the oldest APPROVED
video) and the dashboard's manual "Upload to YouTube" button
(dashboard/app/main.py, a specific video_id from a button click) call
into these rather than duplicating the upload+thumbnail+localizations
sequence.
"""

import logging
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml
from sqlalchemy import func, or_, select

from shared.calendar import load_calendar, next_long_form_slot, short_slot
from shared.config import settings
from shared.db import claim_oldest_video, get_channel, get_session
from shared.notify import notify_telegram
from shared.models import Channel, StateTransition, SubNichePlaylist, Video, VideoState
from shared.youtube_client import YouTubeClient
from shared.stored_rules import stored_concept, stored_topic
from shared.youtube_metadata import (
    MARK_0017,
    OFF,
    actor_breaks,
    Topic,
    chapter_lines,
    hard_breaks,
    localization_breaks,
    long_description,
    long_title,
    short_description,
    short_tags,
    short_title,
)

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
MEDIA_ROOT = ROOT / "data" / "media"


def _sub_niches_path(slug: str) -> Path:
    return ROOT / "config" / "channels" / slug / "sub_niches.yaml"


def _sub_niche_playlist_ids(slug: str) -> dict[str, str]:
    """name -> playlist_id, skipping any entry without one yet (a
    sub-niche added to the yaml before its playlist is created)."""
    doc = yaml.safe_load(_sub_niches_path(slug).read_text(encoding="utf-8"))
    return {
        entry["name"]: entry["playlist_id"]
        for entry in doc["sub_niches"]
        if entry.get("playlist_id")
    }


PRIVACY_STATUS = "private"
# Spec 0024 (Requirement 8): every upload, long-form and Short, declares English as its audio
# language - the narration is always English (config/channels/<slug>/sources.yaml).
AUDIO_LANGUAGE = "en"

# US market prime-time slot, per channel/niche (2026-08-23, revised
# 2026-08-26) - both channels' audience is US-focused (config/niches.yaml,
# idea_gen's NICHE framing), but "prime time" isn't one hour for every
# niche: Mind Patterns (psychology/self-help) is an unwind-at-night
# watch, so it keeps the original 7pm ET evening slot; Delta Ledger
# (business/tech news, historical-parallel framing) is a
# check-before/during-work read, closer to how people actually consume
# business news - 7am ET instead. Neither is backed by this channel's own
# watch-time data yet (config/geo-schedule.yaml is still an unpopulated
# placeholder, brand new channels don't have enough history) - these are
# reasoned first-pass defaults per CLAUDE.md section 5.3's intent, meant
# to be replaced once real per-channel Analytics data accumulates, not
# left as a permanent guess. Uses America/New_York (not a fixed UTC
# offset) so this stays correct across the EST/EDT transition instead of
# silently drifting an hour twice a year.
PUBLISH_TIMEZONE = ZoneInfo("America/New_York")
DEFAULT_PUBLISH_HOUR_LOCAL = 19  # 7:00 PM - fallback for any channel not listed below
PUBLISH_HOUR_LOCAL_BY_SLUG = {
    "mind_patterns": 19,  # 7:00 PM - evening unwind watch
    "line_item": 16,  # 4:00 PM - its calendar.yaml decides; this is the fallback (spec 0033)
    "delta_ledger": 7,  # 7:00 AM - before/during-work business-news read
}


def _aware(dt: datetime | None) -> datetime | None:
    """A stored time without a zone is UTC (the columns are timestamptz; a
    driver that drops the zone, like SQLite's, still means UTC)."""
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


def _publish_lead() -> timedelta:
    """Spec 0016 (B-26): a picked slot is at least this far after now."""
    return timedelta(minutes=settings.publish_lead_minutes)


async def _next_publish_at(session, channel: Channel, column) -> datetime:
    """Each channel keeps its own daily publish queue at its own niche-
    appropriate hour (PUBLISH_HOUR_LOCAL_BY_SLUG), long-form and Shorts
    tracked separately (`column` is Video.scheduled_publish_at or
    Video.shorts_scheduled_publish_at) - every upload takes the next day
    after whichever slot this channel/kind has already claimed furthest
    out, so uploads queue up one-per-day instead of colliding on "now +
    a few hours" (the previous behavior, before a real daily cadence
    existed).

    Always re-anchored to be strictly after the actual current moment,
    not just "the day after the last slot" - found live 2026-08-26: a
    video approved+uploaded ~15+ hours after its PENDING_REVIEW (a slow
    human-review-plus-pipeline-retry night, not unusual) computed a
    "next slot" that was already in the past by the time the real upload
    API call ran, and YouTube's own behavior for a publishAt already in
    the past is to just publish immediately - silently skipping the
    scheduling entirely instead of erroring. Advancing day-by-day until
    the target is genuinely ahead of now closes that gap regardless of
    how long approval took.

    Spec 0015: a channel with a publishing calendar takes the next calendar
    day instead (shared.calendar.next_long_form_slot) for its long-form
    videos; its Shorts follow their own long-form (_shorts_publish_at).

    Spec 0016 (B-26): on every path the slot is also at least
    settings.publish_lead_minutes after now, so an upload that finishes
    after a too-close slot is never published at once."""
    lead = _publish_lead()
    calendar = load_calendar(channel.slug)
    if calendar is not None and column is Video.scheduled_publish_at:
        latest = _aware(await session.scalar(select(func.max(column)).where(Video.channel_id == channel.id)))
        return next_long_form_slot(calendar, latest, datetime.now(timezone.utc), lead).astimezone(timezone.utc)
    publish_hour = PUBLISH_HOUR_LOCAL_BY_SLUG.get(channel.slug, DEFAULT_PUBLISH_HOUR_LOCAL)
    now_utc = datetime.now(timezone.utc)
    now_local = now_utc.astimezone(PUBLISH_TIMEZONE)
    latest = await session.scalar(select(func.max(column)).where(Video.channel_id == channel.id))
    if latest is not None:
        next_date = latest.astimezone(PUBLISH_TIMEZONE).date() + timedelta(days=1)
    else:
        next_date = now_local.date() if now_local.hour < publish_hour else now_local.date() + timedelta(days=1)
    target_local = datetime(next_date.year, next_date.month, next_date.day, publish_hour, 0, tzinfo=PUBLISH_TIMEZONE)
    # Compared in UTC: two times in the same ZoneInfo compare and add in wall-clock time, which
    # is off by an hour across a daylight-saving change (spec 0016, review r1, Low-1).
    while target_local.astimezone(timezone.utc) <= now_utc or target_local.astimezone(timezone.utc) < now_utc + lead:
        target_local += timedelta(days=1)
    return target_local.astimezone(timezone.utc)


def _format_publish_at(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")


# Moved to shared/youtube_metadata.py (spec 0008); the name stays for callers.
_format_chapters = chapter_lines


def _build_metadata(video: Video, channel: Channel, publish_at: str) -> dict:
    title = long_title(video)
    description = long_description(video)

    return {
        "snippet": {
            "title": title,
            "description": description,
            "tags": video.metadata_tags,
            "categoryId": channel.youtube_category_id,
            # Required for the later update_video_localizations() call to
            # succeed - found for real: YouTube rejects adding
            # `localizations` with a 400 ("defaultLanguageNotSet") unless
            # the video's own default-language snippet is explicitly
            # declared. All scripts are English (config/channels/<slug>/sources.yaml).
            "defaultLanguage": "en",
            "defaultAudioLanguage": AUDIO_LANGUAGE,
        },
        "status": {
            "privacyStatus": PRIVACY_STATUS,
            "publishAt": publish_at,
            "selfDeclaredMadeForKids": False,
            # BR-6: every video has a synthetic voice, so the disclosure is always on -
            # never read from the video row, where an empty flag would mean "no" (spec 0006).
            "containsSyntheticMedia": True,
        },
    }


def _build_shorts_metadata(video: Video, channel: Channel, publish_at: str) -> dict:
    """Shorts get their own YouTube video (a distinct upload from the
    long-form one), with its own title/description from metadata_gen
    (shorts_title/shorts_description) - NOT the long-form title reused
    and NOT shorts_segment's raw spoken-narration text dumped as prose.
    Found for real (youtube-strategist audit, 2026-08-17): Shorts get
    ~440x the long-form videos' views but only ~0.3% of that traffic
    ever reached the long-form video - a copied title competing with
    itself in search, and a 1000+ char narration transcript burying the
    "watch the full video" link below the fold, were both live causes.
    Falls back to the old behavior for videos that reached ASSEMBLED
    before shorts_title/shorts_description existed."""
    title = short_title(video)
    description = short_description(video)
    tags = short_tags(video)

    return {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": channel.youtube_category_id,
            "defaultLanguage": "en",
            "defaultAudioLanguage": AUDIO_LANGUAGE,
        },
        "status": {
            "privacyStatus": PRIVACY_STATUS,
            "publishAt": publish_at,
            "selfDeclaredMadeForKids": False,
            # BR-6: every video has a synthetic voice, so the disclosure is always on -
            # never read from the video row, where an empty flag would mean "no" (spec 0006).
            "containsSyntheticMedia": True,
        },
    }


async def _add_to_playlist(
    client: YouTubeClient, channel: Channel, youtube_video_id: str, sub_niche: str | None = None
) -> None:
    """Adds to the catch-all "all episodes" playlist and, if the video has
    a matching entry in config/sub_niches.yaml, its sub-niche playlist too
    - a cold-start channel has no watch-history/session-extension signal
    otherwise (youtube-strategist channel audit, 2026-08-20 Stage 1 fix:
    the channel had exactly one playlist before this)."""
    playlist_id = channel.youtube_playlist_id_all_episodes
    if playlist_id:
        try:
            await client.add_video_to_playlist(youtube_video_id, playlist_id)
        except Exception as exc:
            logger.warning("uploader: add_video_to_playlist failed for %s (non-fatal): %s", youtube_video_id, exc)

    if sub_niche:
        # Spec 0024 (plan R-13b): a playlist created by an approved channel-change list lives in
        # sub_niche_playlists (the yaml ships inside the image); the yaml's playlist_id is the fallback.
        sub_niche_playlist_id = (await _stored_playlist_id(channel, sub_niche)
                                 or _sub_niche_playlist_ids(channel.slug).get(sub_niche))
        if sub_niche_playlist_id:
            try:
                await client.add_video_to_playlist(youtube_video_id, sub_niche_playlist_id)
            except Exception as exc:
                logger.warning(
                    "uploader: add_video_to_playlist (sub-niche %s) failed for %s (non-fatal): %s",
                    sub_niche, youtube_video_id, exc,
                )
        else:
            logger.info("uploader: no playlist_id configured for sub_niche=%r, skipping", sub_niche)


async def _stored_playlist_id(channel: Channel, sub_niche: str) -> str | None:
    """The sub-niche's playlist from sub_niche_playlists, or None. A failed read is not fatal:
    the yaml is the fallback and the upload has already succeeded."""
    try:
        channel_id = channel.id
        async with get_session() as session:
            return (await session.execute(
                select(SubNichePlaylist.playlist_id).where(SubNichePlaylist.channel_id == channel_id,
                                                           SubNichePlaylist.sub_niche == sub_niche)
            )).scalars().first()
    except Exception as exc:
        logger.warning("uploader: sub_niche_playlists read failed for %r (using the yaml): %s", sub_niche, exc)
        return None


class MetadataBlocked(Exception):
    """The upload was stopped before any YouTube call: the video's metadata
    breaks a YouTube hard limit or was blocked at review (spec 0008)."""


class ShortWithoutLongForm(Exception):
    """Spec 0015: on a calendar channel a Short follows its own long-form, so
    it is not sent to YouTube before the long-form is uploaded."""


async def _shorts_publish_at(session, channel: Channel, video: Video) -> datetime:
    """Requirement 3: on a calendar channel, the Short's own long-form day plus
    the calendar's Short offset, at its Short hour (spec 0022: the same day, one
    hour before, on both channels) - or the next Short day when that moment has
    passed; a channel
    without a calendar keeps its daily Shorts queue. Raises
    ShortWithoutLongForm after recording why - the video's state and
    metadata are left as they are, so its long-form can still go out."""
    calendar = load_calendar(channel.slug)
    if calendar is None:
        return await _next_publish_at(session, channel, Video.shorts_scheduled_publish_at)
    if video.youtube_video_id and video.scheduled_publish_at:
        return short_slot(calendar, _aware(video.scheduled_publish_at), datetime.now(timezone.utc),
                          _publish_lead()).astimezone(timezone.utc)
    reason = "the long-form video is not on YouTube yet - upload it first; its Short follows it (spec 0015)"
    session.add(
        StateTransition(
            id=uuid.uuid4(),
            video_id=video.id,
            from_state=video.state,
            to_state=video.state,
            reason=f"uploader: Shorts upload stopped - {reason}",
        )
    )
    await session.commit()
    await notify_telegram(f"⛔ YTSystem: Shorts upload of {video.title!r} stopped before YouTube - {reason}.")
    raise ShortWithoutLongForm(reason)


async def _topic_concept(session, video: Video):
    """Spec 0013: the concept whose topic rules this upload must still meet, or OFF
    (shared/stored_rules.py). The channel is read only when a concept was recorded."""
    if "concept" not in (video.metadata_validation or {}):
        return OFF
    channel = await get_channel(session, video.channel_id)
    return stored_concept(video, channel.slug)


async def _actor_topic(session, video: Video) -> Topic | None:
    """Spec 0017: the actor and sources rules this upload must still meet, or None
    (shared/stored_rules.py)."""
    if (video.metadata_validation or {}).get("topic") != MARK_0017:
        return None
    channel = await get_channel(session, video.channel_id)
    return stored_topic(video, channel.slug)


def _upload_breaks(video: Video, concept=OFF) -> list[str]:
    """Blocked at review, or a hard limit broken in what is about to be sent.
    Videos from before spec 0008 have no stored result - the limits are
    still checked here. Spec 0013: the topic rules (concept-first title,
    the source line everywhere) are checked again; a break never uploads."""
    stored = video.metadata_validation or {}
    if stored.get("status") == "blocked":
        return list(stored.get("hard") or ["blocked at review"])
    return [str(b) for b in hard_breaks(video, include_localizations=False, concept=concept)]


def _actor_upload_breaks(video: Video, topic: Topic | None) -> list[str]:
    """Spec 0017: the main actor, "quietly" and the Sources block, checked again; a break
    never uploads. None = metadata not made under the rules - nothing to check."""
    return [] if topic is None else [str(b) for b in actor_breaks(video, topic)]


async def _stop_upload(session, video: Video, which: str, breaks: list[str]) -> None:
    """Record why, mark the video blocked (so the uploader's claim skips it
    instead of retrying every tick), alert, and send nothing."""
    video.metadata_validation = {
        **(video.metadata_validation or {}),
        "status": "blocked",
        "hard": breaks,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }
    video.claimed_at = None
    session.add(
        StateTransition(
            id=uuid.uuid4(),
            video_id=video.id,
            from_state=video.state,
            to_state=video.state,
            reason=f"uploader: {which} upload stopped, metadata breaks YouTube limits - " + "; ".join(breaks),
        )
    )
    await session.commit()
    await notify_telegram(
        f"⛔ YTSystem: {which} upload of {video.title!r} stopped before YouTube - "
        + "; ".join(breaks[:5])
        + ". Regenerate its metadata (spec 0008)."
    )


class UploadNotAllowed(Exception):
    """Spec 0030: the video is not approved (any more), so nothing is sent to YouTube."""


LONG_FORM_STATES = (VideoState.APPROVED,)
SHORT_STATES = (VideoState.APPROVED, VideoState.UPLOADED, VideoState.PUBLISHED, VideoState.ANALYZED)


def _require_state(video: Video, allowed: tuple[VideoState, ...]) -> None:
    if video.state not in allowed:
        raise UploadNotAllowed(f"the video is {video.state.value}, not approved - nothing was sent to YouTube")


async def _mark_uploading(video_id, allowed: tuple[VideoState, ...]) -> None:
    """Spec 0030 (plan R-6): saves the claim first and reads the state after it. The late reject is
    one conditional write that refuses a claimed row, so it is either seen here or refused there."""
    async with get_session() as session:
        video = await session.get(Video, video_id)
        video.claimed_at = datetime.now(timezone.utc)
        await session.commit()
    async with get_session() as session:
        _require_state(await session.get(Video, video_id), allowed)


async def _send(client: YouTubeClient, video_id, allowed: tuple[VideoState, ...], data: bytes, metadata: dict) -> str:
    """The upload itself, marked while it runs; a failed one gives the video back at once."""
    try:
        await _mark_uploading(video_id, allowed)
        return await client.upload_video(data, metadata)
    except Exception:
        try:
            async with get_session() as session:
                (await session.get(Video, video_id)).claimed_at = None
                await session.commit()
        except Exception:
            logger.exception("uploader: the upload mark of %s was not cleared - it ends after 30 minutes", video_id)
        raise


async def upload_video_by_id(video_id) -> str:
    """Uploads an approved video's long-form cut (spec 0030: any other state is refused here, not
    only by the callers)."""
    async with get_session() as session:
        video = await session.get(Video, video_id)
        _require_state(video, LONG_FORM_STATES)
        breaks = _upload_breaks(video, await _topic_concept(session, video)) + _actor_upload_breaks(
            video, await _actor_topic(session, video))
        if breaks:
            await _stop_upload(session, video, "long-form", breaks)
            raise MetadataBlocked("; ".join(breaks))
        channel = await get_channel(session, video.channel_id)
        publish_at_dt = await _next_publish_at(session, channel, Video.scheduled_publish_at)
        video_bytes = (MEDIA_ROOT / video.video_path).read_bytes()
        thumbnail_bytes = (MEDIA_ROOT / video.thumbnail_path).read_bytes()
        metadata = _build_metadata(video, channel, _format_publish_at(publish_at_dt))
        # Spec 0008 (amended, M-2): a translation that breaks a limit is not
        # sent - it would make YouTube refuse all 18 - and never blocks the video.
        localizations = {
            lang: entry for lang, entry in (video.localizations or {}).items()
            if not localization_breaks({lang: entry})
        } or None
        if video.localizations and len(localizations or {}) < len(video.localizations):
            logger.warning("uploader: %s - translations over YouTube's limits not sent: %s", video.id,
                           sorted(set(video.localizations) - set(localizations or {})))
        from_state = video.state
        sub_niche = video.sub_niche

    client = YouTubeClient(channel)
    youtube_video_id = await _send(client, video_id, LONG_FORM_STATES, video_bytes, metadata)

    # Commit the real, now-irreversible upload before attempting
    # anything else - a later failure (e.g. the thumbnail call) must
    # never leave the DB claiming this video is unuploaded when it's
    # actually live on YouTube (found for real: a fresh channel gets a
    # 403 on thumbnails.set until it completes YouTube's phone
    # verification - not something this code can fix or retry around).
    async with get_session() as session:
        video = await session.get(Video, video_id)
        video.youtube_video_id = youtube_video_id
        video.uploaded_at = datetime.now(timezone.utc)
        video.scheduled_publish_at = publish_at_dt
        video.state = VideoState.UPLOADED
        video.claimed_at = None  # release the claim now, not after grace_seconds - see Video.claimed_at's docstring
        session.add(
            StateTransition(
                id=uuid.uuid4(),
                video_id=video.id,
                from_state=from_state,
                to_state=VideoState.UPLOADED,
                reason=(
                    f"uploader: youtube_video_id={youtube_video_id}, privacyStatus={PRIVACY_STATUS}, "
                    f"publishAt={_format_publish_at(publish_at_dt)}"
                ),
            )
        )
        await session.commit()

    try:
        await client.set_video_thumbnail(youtube_video_id, thumbnail_bytes)
    except Exception as exc:
        logger.warning(
            "uploader: set_video_thumbnail failed for %s (video stays UPLOADED, YouTube will use an "
            "auto-generated thumbnail until this is retried/fixed manually): %s",
            youtube_video_id,
            exc,
        )

    if localizations:
        try:
            await client.update_video_localizations(youtube_video_id, localizations)
        except Exception as exc:
            logger.warning(
                "uploader: update_video_localizations failed for %s (video stays UPLOADED with "
                "English-only metadata, not fatal): %s",
                youtube_video_id,
                exc,
            )

    await _add_to_playlist(client, channel, youtube_video_id, sub_niche)

    return youtube_video_id


async def upload_shorts_by_id(video_id) -> str:
    """Uploads a specific video's Shorts cut as its own separate YouTube
    video, once the video is approved (spec 0030). Independent of the long-form upload - a video
    can have its long-form upload and Shorts upload happen in either
    order, or not at all."""
    async with get_session() as session:
        video = await session.get(Video, video_id)
        _require_state(video, SHORT_STATES)
        breaks = _upload_breaks(video, await _topic_concept(session, video)) + _actor_upload_breaks(
            video, await _actor_topic(session, video))
        if breaks:
            await _stop_upload(session, video, "Shorts", breaks)
            raise MetadataBlocked("; ".join(breaks))
        channel = await get_channel(session, video.channel_id)
        publish_at_dt = await _shorts_publish_at(session, channel, video)
        shorts_bytes = (MEDIA_ROOT / video.shorts_video_path).read_bytes()
        metadata = _build_shorts_metadata(video, channel, _format_publish_at(publish_at_dt))

    client = YouTubeClient(channel)
    shorts_youtube_video_id = await _send(client, video_id, SHORT_STATES, shorts_bytes, metadata)

    async with get_session() as session:
        video = await session.get(Video, video_id)
        video.shorts_youtube_video_id = shorts_youtube_video_id
        video.claimed_at = None
        video.shorts_scheduled_publish_at = publish_at_dt
        if video.youtube_video_id:  # spec 0015: listed and reminded once both are public (review r1, L-1)
            video.related_video = "pending"
        session.add(
            StateTransition(
                id=uuid.uuid4(),
                video_id=video.id,
                from_state=video.state,
                to_state=video.state,
                reason=(
                    f"uploader: shorts_youtube_video_id={shorts_youtube_video_id}, "
                    f"publishAt={_format_publish_at(publish_at_dt)}"
                ),
            )
        )
        await session.commit()

    await _add_to_playlist(client, channel, shorts_youtube_video_id)

    return shorts_youtube_video_id


async def run_uploader() -> str | None:
    async with get_session() as session:
        video_id = await claim_oldest_video(
            session,
            Video.state == VideoState.APPROVED,
            # spec 0008: a blocked video is never claimed - approval does not upload it
            or_(
                Video.metadata_validation.is_(None),
                Video.metadata_validation["status"].as_string() != "blocked",
            ),
        )
        if video_id is None:
            return None

    return await upload_video_by_id(video_id)
