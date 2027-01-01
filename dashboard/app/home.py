"""The home page's data (spec 0034): what waits for the owner, what is being made, what goes public next.
Read-only; the page's wording is in templates/index.html."""

import logging
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select

from shared.config import settings
from shared.models import Channel, LlmUsageDay, Video, VideoState

logger = logging.getLogger(__name__)

ISTANBUL = ZoneInfo("Europe/Istanbul")
STATE_NAMES = {
    "IDEA": "Fikir", "SCRIPTED": "Senaryo", "ORIGINALITY_PASSED": "Özgünlük tamam", "ASSETS_READY": "Görsel ve ses hazır",
    "ASSEMBLED": "Montaj tamam", "METADATA_READY": "Başlık hazır", "PENDING_REVIEW": "İnceleme bekliyor",
    "APPROVED": "Onaylandı", "UPLOADED": "Yüklendi", "PUBLISHED": "Yayında", "ANALYZED": "Ölçüldü", "REJECTED": "Reddedildi",
}
# The line on the home page: where a video stands from the idea to the owner's desk.
STEPS = (
    ("Fikir", ("IDEA",)), ("Senaryo", ("SCRIPTED",)), ("Özgünlük", ("ORIGINALITY_PASSED",)),
    ("Görsel ve ses", ("ASSETS_READY",)), ("Montaj", ("ASSEMBLED", "METADATA_READY")),
    ("İnceleme", ("PENDING_REVIEW",)), ("Yükleme", ("APPROVED",)),
)
DAYS = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")
MONTHS = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık")
NEXT_PUBLICATIONS = 6
UPLOAD_CLAIM = timedelta(minutes=30)  # services/uploader/generator.py, _mark_uploading
MISSING_SHORT_FOR = timedelta(days=30)  # older videos without a Short are history, not a task


def state_name(value: str) -> str:
    return STATE_NAMES.get(value, value.replace("_", " ").capitalize())


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def local_time(value: datetime | None, now: datetime | None = None) -> str:
    """"bugün 19:09", "yarın 03:00", "3 Ocak 19:09" - Istanbul time, where the owner lives."""
    if value is None:
        return ""
    at = _aware(value).astimezone(ISTANBUL)
    today = (now or datetime.now(timezone.utc)).astimezone(ISTANBUL).date()
    day = {0: "bugün", 1: "yarın", -1: "dün"}.get((at.date() - today).days)
    if day is None:
        day = f"{at.day} {MONTHS[at.month - 1]}" + (f" {at.year}" if at.year != today.year else "")
    return f"{day} {at:%H:%M}"


def today_line(now: datetime | None = None) -> str:
    at = (now or datetime.now(timezone.utc)).astimezone(ISTANBUL)
    return f"{at.day} {MONTHS[at.month - 1]} {at.year}, {DAYS[at.weekday()]}"


def _publications(videos, now: datetime) -> list[dict]:
    out = []
    for v in videos:
        for kind, at, youtube_id in (("Video", v.scheduled_publish_at, v.youtube_video_id),
                                     ("Short", v.shorts_scheduled_publish_at, v.shorts_youtube_video_id)):
            if at is not None and youtube_id and _aware(at) > now:
                out.append({"at": _aware(at), "kind": kind, "video": v})
    return sorted(out, key=lambda p: p["at"])[:NEXT_PUBLICATIONS]


def _uploading(video: Video, now: datetime) -> bool:
    return video.claimed_at is not None and _aware(video.claimed_at) > now - UPLOAD_CLAIM


def _refused(video: Video) -> bool:
    return (video.metadata_validation or {}).get("status") == "blocked"


async def overview(session_factory: Callable, now: datetime | None = None) -> dict | None:
    """`half`: the long video is on YouTube, its Short is not (`no_short`: and cannot be, YouTube would refuse its texts). `stuck`: approved, but YouTube would refuse its texts.
    An upload that runs now is nobody's task. None when the database cannot be read - the home page still opens and says so."""
    now = now or datetime.now(timezone.utc)
    shown = [VideoState(s) for _, states in STEPS for s in states]
    try:
        async with session_factory() as session:
            channels = (await session.execute(
                select(Channel).where(Channel.status != "placeholder").order_by(Channel.name))).scalars().all()
            counts = (await session.execute(
                select(Video.channel_id, Video.state, func.count()).where(Video.state.in_(shown))
                .group_by(Video.channel_id, Video.state))).all()
            waiting = (await session.execute(
                select(Video).where(Video.state.in_([VideoState.PENDING_REVIEW, VideoState.APPROVED]))
                .order_by(Video.created_at.asc()))).scalars().all()
            half = (await session.execute(
                select(Video).where(
                    Video.state.in_([VideoState.UPLOADED, VideoState.PUBLISHED, VideoState.ANALYZED]),
                    Video.shorts_video_path.is_not(None), Video.shorts_youtube_video_id.is_(None),
                    Video.uploaded_at > now - MISSING_SHORT_FOR)
                .order_by(Video.created_at.asc()))).scalars().all()
            related = (await session.execute(
                select(Video).where(
                    Video.related_video.in_(["pending", "reminded"]), Video.shorts_scheduled_publish_at <= now,
                    Video.youtube_video_id.is_not(None), Video.scheduled_publish_at <= now)
                .order_by(Video.shorts_scheduled_publish_at.asc()))).scalars().all()
            scheduled = (await session.execute(
                select(Video).where(or_(Video.scheduled_publish_at > now, Video.shorts_scheduled_publish_at > now))
            )).scalars().all()
            requests = await session.scalar(
                select(LlmUsageDay.requests).where(LlmUsageDay.day == now.astimezone(timezone.utc).strftime("%Y-%m-%d")))
    except Exception as exc:
        logger.warning("dashboard: home page data unavailable: %r", exc)
        return None
    by_state: dict = {}
    for channel_id, state, n in counts:
        by_state[(channel_id, state.value)] = n
    lines = [{"channel": c, "steps": [
        {"name": name, "count": sum(by_state.get((c.id, s), 0) for s in states)} for name, states in STEPS]}
        for c in channels if c.status == "active"]
    approved = [v for v in waiting if v.state == VideoState.APPROVED and not _uploading(v, now)]
    return {
        "review": [v for v in waiting if v.state == VideoState.PENDING_REVIEW],
        "upload": [v for v in approved if not _refused(v)],
        "stuck": [v for v in approved if _refused(v)],
        "half": [v for v in half if not _uploading(v, now) and not _refused(v)],
        "no_short": [v for v in half if _refused(v)],
        "related": related,
        "lines": lines,
        "resting": [c for c in channels if c.status != "active"],
        "next": _publications(scheduled, now),
        "requests": int(requests or 0),
        "requests_cap": int(settings.claude_daily_request_cap),
    }
