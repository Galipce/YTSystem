"""Spec 0015 — the publishing calendar's slot rules (shared/calendar.py)."""

from datetime import datetime, timezone

import pytest

from shared import calendar as C
from tests.conftest import on_the_hour

ET = C.TIMEZONE
MP = on_the_hour("mind_patterns")  # plan 0019, R-1: the calendar as it shipped


def et(y, m, d, h, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=ET)


def local(dt):
    return dt.astimezone(ET)


def test_mind_patterns_calendar_is_the_specs():
    # Plan 0019, R-1: the real files since spec 0019 - 19:00 and 12:00, minutes within 0-45.
    # Spec 0022 (plan R-1): every day, the Short the same day one hour before (18:00 and 11:00).
    every_day = frozenset(range(7))
    assert C.load_calendar("mind_patterns") == C.Calendar(every_day, 19, 0, 45, shorts_hour=18)
    # Plan 0017, A-3: Delta Ledger has its own calendar since spec 0017; a channel without the file
    # keeps the daily rhythm (AC-5, tests/test_uploader_calendar.py).
    assert C.load_calendar("delta_ledger") == C.Calendar(every_day, 12, 0, 45, shorts_hour=11)


def test_missing_config_folder_raises(tmp_path):
    with pytest.raises(RuntimeError, match="config/channels"):
        C.load_calendar("mind_patterns", tmp_path / "nowhere")


def test_calendar_comes_from_the_file(tmp_path):
    folder = tmp_path / "config" / "channels" / "x"
    folder.mkdir(parents=True)
    (folder / "calendar.yaml").write_text("long_form: {weekdays: [Tue, sat], hour: 7}\nshorts_offset_days: 2\n")
    assert C.load_calendar("x", tmp_path) == C.Calendar(frozenset({1, 5}), 7, 2)


# --- AC-1: long-form slots -------------------------------------------------------------------


@pytest.mark.parametrize("latest, now, expected", [
    (et(2026, 12, 7, 19), et(2026, 12, 7, 20), et(2026, 12, 9, 19)),    # Monday → Wednesday
    (et(2026, 12, 11, 19), et(2026, 12, 10, 9), et(2026, 12, 14, 19)),  # Friday → next Monday
    (None, et(2026, 12, 8, 10), et(2026, 12, 9, 19)),                   # none, Tuesday 10:00 → Wednesday
    (None, et(2026, 12, 7, 19, 30), et(2026, 12, 9, 19)),               # none, Monday 19:30 → Wednesday
    (None, et(2026, 12, 7, 18), et(2026, 12, 7, 19)),                   # none, Monday 18:00 → today 19:00
    (et(2026, 12, 8, 19), et(2026, 12, 8, 12), et(2026, 12, 9, 19)),    # a daily slot from before deploy (Tuesday)
])
def test_long_form_slots_mon_wed_fri(latest, now, expected):
    slot = C.next_long_form_slot(MP, latest, now)
    assert slot == expected
    assert local(slot).weekday() in (0, 2, 4) and local(slot).hour == 19 and local(slot).minute == 0


@pytest.mark.parametrize("latest, expected_utc", [
    (et(2026, 10, 30, 19), datetime(2026, 11, 3, 0, 0, tzinfo=timezone.utc)),   # Fri EDT → Mon EST
    (et(2026, 3, 6, 19), datetime(2026, 3, 9, 23, 0, tzinfo=timezone.utc)),     # Fri EST → Mon EDT
])
def test_slots_keep_19_local_across_dst(latest, expected_utc):
    slot = C.next_long_form_slot(MP, latest, latest)
    assert slot == expected_utc
    assert local(slot).hour == 19 and local(slot).weekday() == 0


# --- AC-2: a missed day stays empty ----------------------------------------------------------


def test_missed_day_stays_empty():
    slot = C.next_long_form_slot(MP, et(2026, 11, 23, 19), et(2026, 12, 10, 12))  # last: a Monday 2+ weeks ago
    assert slot == et(2026, 12, 11, 19)  # Friday this week - not a past day, not Thursday


# --- AC-3: the Short's slot ------------------------------------------------------------------


def test_short_day_after_its_long_form():
    assert C.short_slot(MP, et(2026, 12, 9, 19), et(2026, 12, 8, 12)) == et(2026, 12, 10, 19)  # Wed → Thu
    # The Friday before the November change → Saturday 19:00 local.
    slot = C.short_slot(MP, et(2026, 10, 30, 19), et(2026, 10, 29, 12))
    assert local(slot) == et(2026, 10, 31, 19) and local(slot).hour == 19
    # Across the change itself (a Saturday long-form on a custom calendar): still 19:00 local.
    sat = C.Calendar(frozenset({5}), 19, 1)
    assert local(C.short_slot(sat, et(2026, 10, 31, 19), et(2026, 10, 30, 12))) == et(2026, 11, 1, 19)


@pytest.mark.parametrize("now, expected", [
    (et(2026, 12, 10, 20), et(2026, 12, 12, 19)),  # Thursday's moment passed → Saturday
    (et(2026, 12, 12, 19), et(2026, 12, 15, 19)),  # exactly Saturday 19:00 → Tuesday (strictly after)
])
def test_late_short_takes_next_short_day(now, expected):
    slot = C.short_slot(MP, et(2026, 12, 9, 19), now)
    assert slot == expected
    assert local(slot).weekday() in (1, 3, 5) and local(slot).hour == 19
