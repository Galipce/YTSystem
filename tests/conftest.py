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
SHIPPED_HOUR = 19


def on_the_hour(slug):
    """The channel's real calendar file, read as it shipped before spec 0019."""
    from dataclasses import replace

    from shared import calendar as calendar_module

    real = calendar_module.load_calendar(slug)
    return None if real is None else replace(real, hour=SHIPPED_HOUR, minute_window=0)


@pytest.fixture
def calendar_on_the_hour(monkeypatch):
    """The uploader reads every channel's calendar as it shipped before spec 0019 (on_the_hour)."""
    from dataclasses import replace

    from services.uploader import generator as uploader

    real = uploader.load_calendar

    def load_calendar(slug, *args, **kwargs):
        cal = real(slug, *args, **kwargs)
        return None if cal is None else replace(cal, hour=SHIPPED_HOUR, minute_window=0)

    monkeypatch.setattr(uploader, "load_calendar", load_calendar)
