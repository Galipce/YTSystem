"""Spec 0021 - the eight-week distribution measurement: the fixed window, the thresholds and the
week-8 decision rule. Frozen here on purpose: the spec says they are written before the window
and never change during it, so there is no setting, table or page that can edit them - a change
is a spec change (tests/test_measurement.py pins every value to the spec).

Pure: no I/O. shared/scorecard.py feeds it numbers; the dashboard only displays it.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from statistics import median as _median
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Istanbul")

WINDOW_START = date(2026, 12, 14)  # Monday, 00:00 Europe/Istanbul
WEEKS = 8
WINDOW_END = WINDOW_START + timedelta(weeks=WEEKS) - timedelta(days=1)  # Sunday 2027-02-07
REPORT_DAY = WINDOW_END + timedelta(days=1)  # Monday 2027-02-08: the week-8 decision report
JUDGED_WEEKS = 6  # only videos published in weeks 1-6 are judged (each had >= 2 weeks)

DECIDING_CHANNEL = "mind_patterns"

BASELINE_IMPRESSIONS = 31  # 2026-12-09 diagnosis: median thumbnail impressions per long-form video
MIN_IMPRESSIONS = 300
MIN_CTR = 3.0  # %
MIN_VIEWED_PCT = 30.0  # % average percentage viewed
MIN_BROWSE_SUGGESTED_SHARE = 15.0  # % of the judged videos' combined views
STOP_BELOW = 62  # double the baseline - a fixed number, not recomputed
MIN_JUDGED = 10

# YouTube's names for "Browse features" and "Suggested videos" (insightTrafficSourceType).
BROWSE_SUGGESTED = ("SUBSCRIBER", "RELATED_VIDEO")

MET, NOT_MET, NO_DATA = "met", "not met", "not enough data"
CONTINUE, CHANGE, STOP, NOT_ENOUGH = "continue", "change", "stop", "not enough videos"
WAITING = "waiting for data"

THRESHOLDS = (
    ("impressions", "Median thumbnail impressions per video", f">= {MIN_IMPRESSIONS}"),
    ("ctr", "Median click-through rate", f">= {MIN_CTR:g}%"),
    ("viewed_pct", "Median average percentage viewed", f">= {MIN_VIEWED_PCT:g}%"),
    ("browse_suggested", "Views from Browse features + Suggested videos", f">= {MIN_BROWSE_SUGGESTED_SHARE:g}%"),
)

DECISION_RULE = (
    "continue - all four thresholds met",
    f"change - median impressions >= {MIN_IMPRESSIONS} but another threshold missed, "
    f"or median impressions {STOP_BELOW}-{MIN_IMPRESSIONS - 1}",
    f"stop - median impressions below {STOP_BELOW} (double the 2026-12-09 baseline of "
    f"{BASELINE_IMPRESSIONS}); the owner decides the next step",
    f"not enough videos - fewer than {MIN_JUDGED} judged videos (Mind Patterns long-form "
    f"published in weeks 1-{JUDGED_WEEKS})",
)


def week_of(day: date) -> int:
    """0 before the window, 1-8 inside it, 9 after it."""
    if day < WINDOW_START:
        return 0
    if day > WINDOW_END:
        return WEEKS + 1
    return (day - WINDOW_START).days // 7 + 1


def in_window(day: date | None) -> bool:
    return day is not None and WINDOW_START <= day <= WINDOW_END


def in_judged_weeks(day: date | None) -> bool:
    return day is not None and WINDOW_START <= day < WINDOW_START + timedelta(weeks=JUDGED_WEEKS)


def completed_weeks(today: date) -> int:
    """Whole window weeks finished before `today` (0-8): the week a scorecard sent today covers."""
    if today <= WINDOW_START:
        return 0
    return min(WEEKS, (today - WINDOW_START).days // 7)


def median(values) -> float | None:
    values = [v for v in values if v is not None]
    return float(_median(values)) if values else None


@dataclass(frozen=True)
class Metrics:
    """The four judged numbers; None = no data for that number."""

    impressions: float | None
    ctr: float | None
    viewed_pct: float | None
    browse_suggested: float | None
    count: int  # videos the medians were taken over


def statuses(m: Metrics) -> dict[str, str]:
    def status(value, minimum):
        if value is None or m.count == 0:
            return NO_DATA
        return MET if value >= minimum else NOT_MET

    return {
        "impressions": status(m.impressions, MIN_IMPRESSIONS),
        "ctr": status(m.ctr, MIN_CTR),
        "viewed_pct": status(m.viewed_pct, MIN_VIEWED_PCT),
        "browse_suggested": status(m.browse_suggested, MIN_BROWSE_SUGGESTED_SHARE),
    }


def decide(m: Metrics) -> str:
    """Requirement 3, applied mechanically. A missing number is never a pass and never a
    "change" either (review r1, H-2): the decision waits for it - unless it is already settled
    by impressions (stop, or change below 300) or by a threshold already missed (change,
    review r2, Low-1)."""
    if m.count < MIN_JUDGED:
        return NOT_ENOUGH
    if m.impressions is None:
        return WAITING
    if m.impressions < STOP_BELOW:
        return STOP
    if m.impressions < MIN_IMPRESSIONS:
        return CHANGE
    found = statuses(m)
    if NOT_MET in found.values():
        return CHANGE  # a known miss settles it, whatever is still missing (review r2, Low-1)
    if NO_DATA in found.values():
        return WAITING
    return CONTINUE
