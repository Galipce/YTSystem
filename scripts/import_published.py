"""Import a channel's already-published videos (spec 0007, requirement 7).

Reads the channel's public /videos and /shorts tabs with yt-dlp - no YouTube Data API
call, no quota - and keeps id, title and publish date in `published_videos`
so idea_gen can avoid repeating them. Re-running adds only new ids. Called
by `scripts/bootstrap_channels.py --import-published`.
"""

import re
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone

import httpx
from sqlalchemy import select

from shared.models import PublishedVideo


def _date_of(entry: dict) -> datetime | None:
    for key in ("timestamp", "release_timestamp"):
        value = entry.get(key)
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value, tz=timezone.utc)
    day = entry.get("upload_date")
    if isinstance(day, str) and len(day) == 8 and day.isdigit():
        return datetime.strptime(day, "%Y%m%d").replace(tzinfo=timezone.utc)
    return None


def _yt_dlp_listing(channel_url: str) -> list[dict]:
    """Both public tabs: YouTube lists Shorts on /shorts, not on /videos
    (bug 2026-12-09: Mind Patterns kept 64 of 122). A channel with only one
    kind has no tab for the other - that refusal is skipped; with neither tab
    the first refusal is raised, as before."""
    import yt_dlp

    entries, missing = [], []
    with yt_dlp.YoutubeDL({"quiet": True, "extract_flat": True, "skip_download": True}) as ydl:
        for tab in ("videos", "shorts"):
            try:
                info = ydl.extract_info(f"{channel_url.rstrip('/')}/{tab}", download=False)
            except Exception as exc:
                if f"does not have a {tab} tab" in str(exc).lower():
                    missing.append(exc)
                    continue
                raise
            # Spec 0017: each entry carries its tab, so the import knows a Short from a long-form video.
            entries.extend({**entry, "_tab": tab} for entry in info.get("entries") or [])
    if len(missing) == 2:
        raise missing[0]
    return entries


def _yt_dlp_video(video_id: str) -> dict:
    import yt_dlp

    with yt_dlp.YoutubeDL({"quiet": True, "skip_download": True}) as ydl:
        return ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False) or {}


KINDS = {"videos": "long", "shorts": "short"}


def list_published_with_kind(
    channel_url: str,
    listing: Callable[[str], list[dict]] = _yt_dlp_listing,
    page: Callable[[str], dict] = _yt_dlp_video,
) -> list[tuple[str, str, datetime | None, str | None]]:
    """[(youtube_video_id, title, published_at | None, kind | None)] from the public page.

    The date comes from the flat listing when it has one, else from one
    read of the video's own page; a date that cannot be read stays None -
    the title still reaches idea_gen (plan 0007, R-1). The kind comes from
    the tab the entry was listed on: "long" (/videos) or "short" (/shorts),
    None when the listing does not say (spec 0017)."""
    rows = []
    for entry in listing(channel_url):
        video_id, title = entry.get("id"), entry.get("title")
        if not video_id or not title:
            continue
        published = _date_of(entry)
        if published is None:
            try:
                published = _date_of(page(video_id))
            except Exception as exc:
                print(f"  {video_id}: no publish date ({type(exc).__name__})")
        rows.append((video_id, title, published, KINDS.get(entry.get("_tab"))))
    return rows


def list_published(
    channel_url: str,
    listing: Callable[[str], list[dict]] = _yt_dlp_listing,
    page: Callable[[str], dict] = _yt_dlp_video,
) -> list[tuple[str, str, datetime | None]]:
    """[(youtube_video_id, title, published_at | None)] from the public page."""
    return [row[:3] for row in list_published_with_kind(channel_url, listing, page)]


async def import_rows(session, channel, rows) -> int:
    """Insert the ids not yet kept for any channel; returns how many were added.

    A row may carry its kind as a fourth item (spec 0017): new rows store it, and a row
    already kept without a kind gets it filled in."""
    ids = [r[0] for r in rows]
    if not ids:
        return 0
    known = set(
        (await session.execute(select(PublishedVideo.youtube_video_id).where(PublishedVideo.youtube_video_id.in_(ids))))
        .scalars()
        .all()
    )
    kinds = {r[0]: r[3] for r in rows if len(r) > 3 and r[3]}
    if kinds and known:
        unkinded = (await session.execute(
            select(PublishedVideo).where(PublishedVideo.youtube_video_id.in_(sorted(known & set(kinds))),
                                         PublishedVideo.kind.is_(None))
        )).scalars().all()
        for row in unkinded:
            row.kind = kinds[row.youtube_video_id]
    added = 0
    for row in rows:
        video_id, title, published = row[:3]
        if video_id in known:
            continue
        session.add(PublishedVideo(channel_id=channel.id, youtube_video_id=video_id, title=title[:512],
                                   published_at=published, kind=kinds.get(video_id)))
        known.add(video_id)
        added += 1
    return added


# --- Spec 0018: the import finishes without page reads; dates from the channel's public feed ---

FEED_URL = "https://www.youtube.com/feeds/videos.xml"
_ATOM = "{http://www.w3.org/2005/Atom}"
_YT = "{http://www.youtube.com/xml/schemas/2015}"
_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")


def listed_rows(
    channel_url: str, listing: Callable[[str], list[dict]] = _yt_dlp_listing,
) -> list[tuple[str, str, datetime | None, str | None]]:
    """[(youtube_video_id, title, listing date | None, kind | None)] from the listing alone -
    never a video's own page (spec 0018, requirement 1). A refused listing raises."""
    rows = []
    for entry in listing(channel_url):
        video_id, title = entry.get("id"), entry.get("title")
        if not video_id or not title:
            continue
        rows.append((video_id, title, _date_of(entry), KINDS.get(entry.get("_tab"))))
    return rows


def parse_feed(text: str | bytes) -> dict[str, datetime]:
    """{video_id: published, UTC} from the channel's Atom feed. Only `yt:videoId` and `published`
    are read, each validated (an 11-character id, an ISO date); anything else is skipped (plan R-4)."""
    dates: dict[str, datetime] = {}
    for entry in ET.fromstring(text).iter(f"{_ATOM}entry"):
        video_id = (entry.findtext(f"{_YT}videoId") or "").strip()
        published = (entry.findtext(f"{_ATOM}published") or "").strip()
        if not _VIDEO_ID.fullmatch(video_id):
            continue
        try:
            when = datetime.fromisoformat(published)
        except ValueError:
            continue
        dates[video_id] = (when if when.tzinfo else when.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
    return dates


def _feed_dates(channel_id: str) -> dict[str, datetime]:
    """The channel's public RSS feed: free, no sign-in, no API key, no quota - and only the
    ~15 most recent uploads (spec 0018, constraints)."""
    response = httpx.get(FEED_URL, params={"channel_id": channel_id}, timeout=20, follow_redirects=True)
    response.raise_for_status()
    return parse_feed(response.content)


def _reason(exc: Exception) -> str:
    return f"{type(exc).__name__}: {exc}"[:200]


class DateSource:
    """A publish date for a video whose listing gave none: the channel's feed first (fetched at
    most once), then one read of the video's own page. After the first refused page read no page
    is read again in this run (plan R-2); a failing feed is asked no more. Nothing raised here
    stops the import (spec 0018, requirement 2). `feed` / `page` default to this module's
    functions, looked up at call time."""

    def __init__(self, channel_id: str | None, feed: Callable[[str], dict] | None = None,
                 page: Callable[[str], dict] | None = None):
        self.channel_id = channel_id
        self._feed, self._page = feed, page
        self._dates: dict[str, datetime] | None = None
        self.feed_error: str | None = None
        self.page_error: str | None = None

    def _feed_lookup(self, video_id: str) -> datetime | None:
        if self._dates is None and self.feed_error is None:
            try:
                if not self.channel_id:
                    raise ValueError("YouTube gave no channel id")
                self._dates = (self._feed or _feed_dates)(self.channel_id)
            except Exception as exc:
                self.feed_error = _reason(exc)
        return (self._dates or {}).get(video_id)

    def date_of(self, video_id: str) -> datetime | None:
        found = self._feed_lookup(video_id)
        if found is not None or self.page_error is not None:
            return found
        try:
            return _date_of((self._page or _yt_dlp_video)(video_id) or {})
        except Exception as exc:
            self.page_error = _reason(exc)
            return None


@dataclass
class ImportReport:
    """One channel's run (spec 0018, requirement 4). `kinds_filled` / `dates_filled` count rows
    already kept that got a missing kind / date; `undated_ids` are the listed videos still
    without a date at the end, new or kept."""

    listed: int = 0
    added: int = 0
    kinds_filled: int = 0
    dates_filled: int = 0
    undated_ids: list[str] = field(default_factory=list)


async def import_channel(session, channel_id, rows, dates: DateSource) -> ImportReport:
    """Keep every listed video (spec 0018). A kept row with a date is never dated again - no feed,
    no page (AC-2); a kept row without one takes the listing's date or `dates.date_of`; a missing
    kind is filled from the tab. A kept row's title and existing date are never touched. A new
    row is added with title, kind and the listing's date or `dates.date_of`, else none."""
    ids = list(dict.fromkeys(r[0] for r in rows))
    report = ImportReport(listed=len(ids))
    kept = {}
    if ids:
        kept = {
            row.youtube_video_id: row
            for row in (await session.execute(
                select(PublishedVideo).where(PublishedVideo.youtube_video_id.in_(ids))
            )).scalars().all()
        }
    seen: set[str] = set()
    for video_id, title, listed_at, kind in rows:
        if video_id in seen:  # listed on both tabs: the first one counts
            continue
        seen.add(video_id)
        row = kept.get(video_id)
        if row is not None:
            if row.kind is None and kind:
                row.kind = kind
                report.kinds_filled += 1
            if row.published_at is None:
                row.published_at = listed_at or dates.date_of(video_id)
                if row.published_at is not None:
                    report.dates_filled += 1
            if row.published_at is None:
                report.undated_ids.append(video_id)
            continue
        published = listed_at or dates.date_of(video_id)
        session.add(PublishedVideo(channel_id=channel_id, youtube_video_id=video_id, title=title[:512],
                                   published_at=published, kind=kind))
        report.added += 1
        if published is None:
            report.undated_ids.append(video_id)
    return report
