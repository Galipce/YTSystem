"""Shared fixtures - only for tests that ask for them by name."""

import pytest


@pytest.fixture
def delta_ledger_without_calendar(monkeypatch):
    """Plan 0017, A-3: Delta Ledger has a calendar since spec 0017. Tests that use it as "a
    channel without a calendar" (the daily slots, spec 0015 AC-5) see it as before - every
    other channel's calendar is read as usual."""
    from services.uploader import generator as uploader
    from shared import calendar as calendar_module

    real = calendar_module.load_calendar

    def load_calendar(slug, *args, **kwargs):
        return None if slug == "delta_ledger" else real(slug, *args, **kwargs)

    monkeypatch.setattr(calendar_module, "load_calendar", load_calendar)
    monkeypatch.setattr(uploader, "load_calendar", load_calendar)


# Plan 0019, R-1: spec 0019 moved Delta Ledger to 12:00 and lets each slot's minute vary. The
# shipped calendar tests (spec 0015, 0016, 0017) keep every assert word for word and run on the
# calendars as they shipped: on the hour, both channels at 19:00. The real files are tested by
# tests/test_calendar_minutes.py.
# Plan 0022, R-1: spec 0022 made both files daily with a same-day Short, so the calendars as they
# shipped in specs 0015/0017 are pinned here instead of derived from today's files - the shipped
# tests keep proving the mechanism word for word. Today's files: tests/test_daily_cadence.py.
SHIPPED_HOUR = 19
SHIPPED_WEEKDAYS = {"mind_patterns": frozenset({0, 2, 4}), "delta_ledger": frozenset({1, 3})}  # Mon/Wed/Fri, Tue/Thu


def _as_shipped(slug, real):
    from dataclasses import replace

    if real is None:
        return None
    if slug in SHIPPED_WEEKDAYS:  # the Short a day later at the long-form hour, as in 0015/0017
        return replace(real, weekdays=SHIPPED_WEEKDAYS[slug], hour=SHIPPED_HOUR, shorts_offset_days=1,
                       minute_window=0, shorts_hour=None)
    return replace(real, hour=SHIPPED_HOUR, minute_window=0)


def on_the_hour(slug):
    """The channel's calendar as it shipped before spec 0019 (and before spec 0022)."""
    from shared import calendar as calendar_module

    return _as_shipped(slug, calendar_module.load_calendar(slug))


@pytest.fixture
def calendar_on_the_hour(monkeypatch):
    """The uploader reads every channel's calendar as it shipped before spec 0019 (on_the_hour)."""
    from services.uploader import generator as uploader

    real = uploader.load_calendar

    def load_calendar(slug, *args, **kwargs):
        return _as_shipped(slug, real(slug, *args, **kwargs))

    monkeypatch.setattr(uploader, "load_calendar", load_calendar)


from shared import planned_ideas  # noqa: E402

REAL_LOAD_PLANNED = planned_ideas.load_planned


@pytest.fixture(autouse=True)
def no_planned_ideas(monkeypatch):
    """Spec 0035: the owner's list changes often, so no other test depends on it; its own tests
    (tests/test_planned_ideas.py) give a list or read the real one."""
    monkeypatch.setattr(planned_ideas, "load_planned", lambda *a, **k: [])
