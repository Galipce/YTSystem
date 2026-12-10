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
