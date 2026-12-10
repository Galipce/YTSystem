"""A channel's publishing calendar (spec 0015).

config/channels/<slug>/calendar.yaml names the weekdays and the local hour of the channel's
long-form videos and how many days after its long-form a Short comes out. Every time is New York
local time, so 19:00 stays 19:00 across a daylight-saving change. A channel without the file has
no calendar: the uploader keeps its daily slots (requirement 1).
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

ROOT = Path(__file__).resolve().parents[1]

TIMEZONE = ZoneInfo("America/New_York")
WEEKDAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
_SEARCH_DAYS = 15  # two weeks and a day always hold a calendar day


@dataclass(frozen=True)
class Calendar:
    weekdays: frozenset[int]  # Monday = 0
    hour: int
    shorts_offset_days: int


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
    return Calendar(days, hour, int(doc.get("shorts_offset_days", 1)))


def _at(day: date, hour: int) -> datetime:
    return datetime(day.year, day.month, day.day, hour, 0, tzinfo=TIMEZONE)


def _far_enough(slot: datetime, now: datetime, lead: timedelta) -> bool:
    """Spec 0016: strictly after now and at least the lead time after it (lead 0 = 0015's rule)."""
    return slot > now and slot >= now + lead


def next_long_form_slot(cal: Calendar, latest: datetime | None, now: datetime,
                        lead: timedelta = timedelta(0)) -> datetime:
    """Requirement 2: the first calendar day and hour after the furthest slot already taken and
    strictly after now - since spec 0016 at least `lead` after now. A calendar day that passed
    without a video stays empty."""
    floor = max(latest, now) if latest is not None else now
    day = floor.astimezone(TIMEZONE).date()
    for _ in range(_SEARCH_DAYS):
        slot = _at(day, cal.hour)
        if day.weekday() in cal.weekdays and _far_enough(slot, now, lead) and (latest is None or slot > latest):
            return slot
        day += timedelta(days=1)
    raise AssertionError("unreachable: a calendar holds at least one weekday")


def short_slot(cal: Calendar, long_form_at: datetime, now: datetime,
               lead: timedelta = timedelta(0)) -> datetime:
    """Requirement 3: the long-form's day plus the offset, at the calendar hour; if that moment
    is not far enough ahead (spec 0016: at least `lead` after now), the next Short day (a
    calendar day plus the offset) that is."""
    slot = _at(long_form_at.astimezone(TIMEZONE).date() + timedelta(days=cal.shorts_offset_days), cal.hour)
    if _far_enough(slot, now, lead):
        return slot
    day = now.astimezone(TIMEZONE).date()
    for _ in range(_SEARCH_DAYS):
        slot = _at(day, cal.hour)
        if (day - timedelta(days=cal.shorts_offset_days)).weekday() in cal.weekdays and _far_enough(slot, now, lead):
            return slot
        day += timedelta(days=1)
    raise AssertionError("unreachable: a calendar holds at least one weekday")
