"""Spec 0021 - the eight-week distribution measurement: the fixed window, the thresholds and the
week-8 decision rule. Frozen here on purpose: the spec says they are written before the window
and never change during it, so there is no setting, table or page that can edit them - a change
is a spec change (tests/test_measurement.py pins every value to the spec).

Spec 0024 (Requirement 1) restarts the window, and spec 0028 once more (migration 0040; the latest
restart counts): migration 0039 records the deploy day in
`measurement_windows`, and the new window starts on the first Monday after it
(`restart_start`). Only the dates move - thresholds, the decision rule and the judged-video
definition below stay as spec 0021 wrote them. `Window` carries the dates; every date helper
takes one (default: the original spec 0021 window).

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


RESTART_REASON = (
    "spec 0024 changed the format (search-first topics and titles, a number-first opening, "
    "declared audio language); the owner restarted the window on 2026-12-16"
)


@dataclass(frozen=True)
class Window:
    """An eight-week measurement window. `restarted_from` is the start of the window it replaced
    (None = the original spec 0021 window); `reason` says why it restarted."""

    start: date
    restarted_from: date | None = None
    reason: str = ""
    recorded_on: date | None = None  # the deploy day the restart was recorded on

    @property
    def end(self) -> date:
        return self.start + timedelta(weeks=WEEKS) - timedelta(days=1)

    @property
    def report_day(self) -> date:
        return self.end + timedelta(days=1)

    @property
    def restarted(self) -> bool:
        return self.restarted_from is not None

    def week_of(self, day: date) -> int:
        """0 before the window, 1-8 inside it, 9 after it."""
        if day < self.start:
            return 0
        if day > self.end:
            return WEEKS + 1
        return (day - self.start).days // 7 + 1

    def in_window(self, day: date | None) -> bool:
        return day is not None and self.start <= day <= self.end

    def in_judged_weeks(self, day: date | None) -> bool:
        return day is not None and self.start <= day < self.start + timedelta(weeks=JUDGED_WEEKS)

    def completed_weeks(self, today: date) -> int:
        """Whole window weeks finished before `today` (0-8): the week a scorecard sent today covers."""
        if today <= self.start:
            return 0
        return min(WEEKS, (today - self.start).days // 7)

    def restart_note(self) -> str | None:
        if not self.restarted:
            return None
        return (f"Window restarted: {self.start} - {self.end} (was from {self.restarted_from}). "
                f"Reason: {self.reason}. Videos published before {self.start} are not judged.")

    def as_dict(self) -> dict:
        return {"start": self.start.isoformat(), "end": self.end.isoformat(),
                "report_day": self.report_day.isoformat(),
                "restarted_from": self.restarted_from.isoformat() if self.restarted_from else None,
                "reason": self.reason, "note": self.restart_note()}


ORIGINAL = Window(WINDOW_START)


def restart_start(deploy_day: date) -> date:
    """The first Monday strictly after `deploy_day` (plan R-3): 00:00 of a Monday deploy day is
    already past, so a Monday deploy starts the window on the next Monday."""
    return deploy_day + timedelta(days=7 - deploy_day.weekday())


def week_of(day: date, window: Window = ORIGINAL) -> int:
    """0 before the window, 1-8 inside it, 9 after it."""
    return window.week_of(day)


def in_window(day: date | None, window: Window = ORIGINAL) -> bool:
    return window.in_window(day)


def in_judged_weeks(day: date | None, window: Window = ORIGINAL) -> bool:
    return window.in_judged_weeks(day)


def completed_weeks(today: date, window: Window = ORIGINAL) -> int:
    """Whole window weeks finished before `today` (0-8): the week a scorecard sent today covers."""
    return window.completed_weeks(today)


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
