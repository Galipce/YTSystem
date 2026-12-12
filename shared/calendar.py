"""A channel's publishing calendar (spec 0015).

config/channels/<slug>/calendar.yaml names the weekdays and the local hour of the channel's
long-form videos and how many days after its long-form a Short comes out. Every time is New York
local time, so 19:00 stays 19:00 across a daylight-saving change. A channel without the file has
no calendar: the uploader keeps its daily slots (requirement 1).

Spec 0019: `minute_window` (default 0) lets a slot's minute vary within 0..window past the hour,
so the channel does not publish at :00 sharp every time. The minute is a hash of the channel, the slot's date
and hour - the same day and hour always give the same minute - so the order of slots, the lead
time and "after the furthest slot already taken" (compared on the hour) are as before.

Spec 0022: `shorts_hour` (optional) is the Short's own hour; without it the Short keeps the
long-form hour. A Short takes the minute of its day's long-form slot, so with `shorts_offset_days: 0`
and `shorts_hour` before `hour` it comes out the same day, exactly `hour - shorts_hour` hours before
its long-form. A long-form slot is picked only when its Short's slot is far enough ahead too.
"""

import hashlib
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

ROOT = Path(__file__).resolve().parents[1]

TIMEZONE = ZoneInfo("America/New_York")
WEEKDAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
_SEARCH_DAYS = 15  # two weeks and a day always hold a calendar day
# Spec 0022 (review r1, L-1): the dashboard button uploads the long-form first and its Short after,
# so the Short slot that decides the long-form's day keeps this much room for that upload.
SHORT_UPLOAD_MARGIN = timedelta(minutes=15)


@dataclass(frozen=True)
class Calendar:
    weekdays: frozenset[int]  # Monday = 0
    hour: int
    shorts_offset_days: int
    minute_window: int = 0  # spec 0019: a slot's minute is 0..minute_window past the hour
    slug: str = field(default="", compare=False)  # spec 0019 (review r1, I-2): mixed into the minute, so two channels on one hour differ
    shorts_hour: int | None = None  # spec 0022: the Short's hour; None = the long-form hour


def calendar_path(slug: str, root: Path = ROOT) -> Path:
    return root / "config" / "channels" / slug / "calendar.yaml"


def load_calendar(slug: str, root: Path = ROOT) -> Calendar | None:
    """The channel's calendar, or None when it has no calendar.yaml.

    A missing config/channels/ is an image built without it, not "no calendar" (spec 0013,
    fix round 1, N-1), so it raises."""
    path = calendar_path(slug, root)
    if not path.parent.parent.is_dir():
        raise RuntimeError(f"{path.parent.parent} is missing from this image - copy config/channels/ into it (spec 0015)")
    if not path.exists():
        return None
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    long_form = doc["long_form"]
    days = frozenset(WEEKDAYS[str(d).lower()[:3]] for d in long_form["weekdays"])
    hour = int(long_form["hour"])
    if not days or not 0 <= hour <= 23:
        raise ValueError(f"{path}: long_form needs at least one weekday and an hour 0-23")
    window = int(doc.get("minute_window", 0))
    if not 0 <= window <= 59:
        raise ValueError(f"{path}: minute_window must be 0-59 (spec 0019)")
    offset = int(doc.get("shorts_offset_days", 1))
    if offset < 0:
        raise ValueError(f"{path}: shorts_offset_days must be 0 or more (spec 0022)")
    shorts_hour = doc.get("shorts_hour")
    if shorts_hour is not None:
        shorts_hour = int(shorts_hour)
        if not 0 <= shorts_hour <= 23:
            raise ValueError(f"{path}: shorts_hour must be 0-23 (spec 0022)")
    if offset == 0 and (hour if shorts_hour is None else shorts_hour) >= hour:
        raise ValueError(f"{path}: with shorts_offset_days 0 the shorts_hour must be before the long-form hour "
                         f"(the Short comes out before its long-form the same day, spec 0022)")
    return Calendar(days, hour, offset, window, slug, shorts_hour)


def slot_minute(day: date, hour: int, window: int, slug: str = "") -> int:
    """Spec 0019: the minute past the hour for this channel, day and hour, 0..window - deterministic."""
    if window <= 0:
        return 0
    digest = hashlib.sha256(f"{slug}:{day.isoformat()}T{hour:02d}".encode()).digest()
    return int.from_bytes(digest[:4], "big") % (window + 1)


def _at(day: date, cal: Calendar) -> datetime:
    return datetime(day.year, day.month, day.day, cal.hour, slot_minute(day, cal.hour, cal.minute_window, cal.slug),
                    tzinfo=TIMEZONE)


def _short_at(day: date, cal: Calendar) -> datetime:
    """Spec 0022: the Short slot of `day` - the Short hour, and the minute that day's long-form slot has."""
    hour = cal.hour if cal.shorts_hour is None else cal.shorts_hour
    return datetime(day.year, day.month, day.day, hour, slot_minute(day, cal.hour, cal.minute_window, cal.slug),
                    tzinfo=TIMEZONE)


def _on_the_hour(slot: datetime) -> datetime:
    return slot.replace(minute=0)


def _far_enough(slot: datetime, now: datetime, lead: timedelta) -> bool:
    """Spec 0016: strictly after now and at least the lead time after it (lead 0 = 0015's rule)."""
    return slot > now and slot >= now + lead


def next_long_form_slot(cal: Calendar, latest: datetime | None, now: datetime,
                        lead: timedelta = timedelta(0)) -> datetime:
    """Requirement 2: the first calendar day and hour after the furthest slot already taken and
    strictly after now - since spec 0016 at least `lead` after now. A calendar day that passed
    without a video stays empty. Spec 0019: "after the furthest slot" compares the hour, so a
    slot taken at 19:00 before deploy is not followed by 19:23 the same day. Spec 0022: that day's
    Short slot (the long-form day plus the offset) must be far enough ahead too - the lead plus
    SHORT_UPLOAD_MARGIN, so the Short still finds that slot after the long-form's upload."""
    floor = max(latest, now) if latest is not None else now
    day = floor.astimezone(TIMEZONE).date()
    for _ in range(_SEARCH_DAYS):
        slot = _at(day, cal)
        if (day.weekday() in cal.weekdays and _far_enough(slot, now, lead)
                and _far_enough(_short_at(day + timedelta(days=cal.shorts_offset_days), cal), now, lead + SHORT_UPLOAD_MARGIN)
                and (latest is None or _on_the_hour(slot) > latest)):
            return slot
        day += timedelta(days=1)
    raise AssertionError("unreachable: a calendar holds at least one weekday")


def short_slot(cal: Calendar, long_form_at: datetime, now: datetime,
               lead: timedelta = timedelta(0)) -> datetime:
    """Requirement 3: the long-form's day plus the offset, at the Short hour (spec 0022:
    `shorts_hour`, else the calendar hour); if that moment is not far enough ahead (spec 0016: at
    least `lead` after now), the next Short day (a calendar day plus the offset) that is."""
    slot = _short_at(long_form_at.astimezone(TIMEZONE).date() + timedelta(days=cal.shorts_offset_days), cal)
    if _far_enough(slot, now, lead):
        return slot
    day = now.astimezone(TIMEZONE).date()
    for _ in range(_SEARCH_DAYS):
        slot = _short_at(day, cal)
        if (day - timedelta(days=cal.shorts_offset_days)).weekday() in cal.weekdays and _far_enough(slot, now, lead):
            return slot
        day += timedelta(days=1)
    raise AssertionError("unreachable: a calendar holds at least one weekday")
