"""Spec 0016 (B-26) — every publish slot the uploader picks is at least the lead time
(PUBLISH_LEAD_MINUTES, default 60) after the moment it is picked: on the calendar long-form and
Short paths and on the daily path, with the boundary exactly at the lead time.

The uploader tests reuse spec 0015's harness (real SQL on aiosqlite, YouTube and Telegram faked)
with a clock the test sets."""

from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from services.uploader import generator as uploader
from shared import calendar as C
from shared.calendar import TIMEZONE as ET
from shared.config import Settings, settings
from shared.models import VideoState
from tests.conftest import on_the_hour
from tests.test_uploader_calendar import env, publish_at  # noqa: F401 - env is the fixture

LEAD = timedelta(minutes=60)
MP = on_the_hour("mind_patterns")  # plan 0019, R-1: the calendar as it shipped


def et(y, m, d, h, mi=0, s=0):
    return datetime(y, m, d, h, mi, s, tzinfo=ET).astimezone(timezone.utc)


@pytest.fixture
def clock(env, monkeypatch):  # noqa: F811 - the imported fixture
    """The uploader's clock, set by the test (after env, which pins it to Thursday noon)."""
    state = {"now": et(2026, 12, 10, 12)}

    class SetDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return state["now"].astimezone(tz) if tz else state["now"].replace(tzinfo=None)

    monkeypatch.setattr(uploader, "datetime", SetDatetime)
    monkeypatch.setattr(settings, "publish_lead_minutes", 60)
    return state


# --- CB-1: calendar long-form ------------------------------------------------------------------


def test_calendar_long_form_lead_boundary():
    # 2026-12-14 is a Monday
    assert C.next_long_form_slot(MP, None, et(2026, 12, 14, 18), LEAD) == et(2026, 12, 14, 19)  # exactly 60 min: taken
    assert C.next_long_form_slot(MP, None, et(2026, 12, 14, 18, 0, 1), LEAD) == et(2026, 12, 16, 19)  # 1 s short: Wednesday


@pytest.mark.parametrize("now, expected", [
    (et(2026, 12, 14, 18), et(2026, 12, 14, 19)),
    (et(2026, 12, 14, 18, 0, 1), et(2026, 12, 16, 19)),
])
async def test_uploader_long_form_respects_lead(env, clock, now, expected, calendar_on_the_hour):  # noqa: F811
    clock["now"] = now
    ch = await env.channel()
    await uploader.upload_video_by_id(await env.video(ch))
    assert publish_at(env.uploads[0]) == expected


# --- CB-2: calendar Short ----------------------------------------------------------------------


def test_calendar_short_lead_boundary():
    long_form = et(2026, 12, 16, 19)  # Wednesday
    assert C.short_slot(MP, long_form, et(2026, 12, 17, 18), LEAD) == et(2026, 12, 17, 19)  # Thursday, exactly 60 min
    assert C.short_slot(MP, long_form, et(2026, 12, 17, 18, 0, 1), LEAD) == et(2026, 12, 19, 19)  # next Short day: Saturday


@pytest.mark.parametrize("now, expected", [
    (et(2026, 12, 17, 18), et(2026, 12, 17, 19)),
    (et(2026, 12, 17, 18, 0, 1), et(2026, 12, 19, 19)),
])
async def test_uploader_short_respects_lead(env, clock, now, expected, calendar_on_the_hour):  # noqa: F811
    clock["now"] = now
    ch = await env.channel()
    video_id = await env.video(ch, youtube_video_id="long1", scheduled_publish_at=et(2026, 12, 16, 19),
                               state=VideoState.UPLOADED)
    await uploader.upload_shorts_by_id(video_id)
    assert publish_at(env.uploads[0]) == expected


# --- CB-3: daily slots, a channel without a calendar ---------------------------------------------


@pytest.mark.parametrize("now, expected", [
    (et(2026, 12, 11, 6), et(2026, 12, 11, 7)),  # Delta Ledger publishes at 07:00 ET: exactly 60 min
    (et(2026, 12, 11, 6, 0, 1), et(2026, 12, 12, 7)),  # 1 s short: the next day
])
async def test_daily_long_form_and_short_lead_boundary(env, clock, now, expected, delta_ledger_without_calendar):  # noqa: F811
    assert C.load_calendar("delta_ledger") is None
    clock["now"] = now
    ch = await env.channel("delta_ledger")
    video_id = await env.video(ch)
    await uploader.upload_video_by_id(video_id)
    await uploader.upload_shorts_by_id(video_id)
    assert [publish_at(m) for m in env.uploads] == [expected, expected]


@pytest.mark.parametrize("lead_minutes, expected", [
    (60, et(2026, 12, 12, 7)),  # today's 07:00 is 30 min ahead: the next day
    (0, et(2026, 12, 11, 7)),  # lead 0: today's rule, strictly after now
])
async def test_daily_taken_slot_inside_lead_moves_a_day(env, clock, monkeypatch, lead_minutes, expected,
                                                       delta_ledger_without_calendar):  # noqa: F811
    monkeypatch.setattr(settings, "publish_lead_minutes", lead_minutes)
    clock["now"] = et(2026, 12, 11, 6, 30)
    ch = await env.channel("delta_ledger")
    await env.video(ch, youtube_video_id="old1", scheduled_publish_at=et(2026, 12, 10, 7), state=VideoState.UPLOADED)
    await uploader.upload_video_by_id(await env.video(ch))
    assert publish_at(env.uploads[0]) == expected


@pytest.mark.parametrize("now, expected", [
    # spring forward (2027-03-14): today+1 07:00 EDT is only 23.5 h after 06:30 EST - too close
    (et(2027, 3, 13, 6, 30), et(2027, 3, 15, 7)),
    # fall back (2026-11-01): 07:00 EST is 24.5 h after 07:30 EDT the day before - far enough
    (et(2026, 10, 31, 7, 30), et(2026, 11, 1, 7)),
])
async def test_daily_lead_is_elapsed_time_across_dst(env, clock, monkeypatch, now, expected,
                                                     delta_ledger_without_calendar):  # noqa: F811
    """Review r1, Low-1: the lead is real elapsed time, not New York wall-clock time."""
    monkeypatch.setattr(settings, "publish_lead_minutes", 1440)
    clock["now"] = now
    ch = await env.channel("delta_ledger")
    await uploader.upload_video_by_id(await env.video(ch))
    assert publish_at(env.uploads[0]) == expected


# --- CB-4: the setting -------------------------------------------------------------------------


def test_lead_setting_bounds(monkeypatch):
    assert Settings.model_fields["publish_lead_minutes"].default == 60
    for good in ("0", "1440", "60"):
        monkeypatch.setenv("PUBLISH_LEAD_MINUTES", good)
        assert Settings(_env_file=None).publish_lead_minutes == int(good)
    for bad in ("-1", "1441", "1.5", "an hour"):
        monkeypatch.setenv("PUBLISH_LEAD_MINUTES", bad)
        with pytest.raises(ValidationError, match="publish_lead_minutes"):
            Settings(_env_file=None)


def test_zero_lead_is_strictly_after_now():
    zero = timedelta(0)
    assert C.next_long_form_slot(MP, None, et(2026, 12, 14, 18, 59, 59), zero) == et(2026, 12, 14, 19)
    assert C.next_long_form_slot(MP, None, et(2026, 12, 14, 19), zero) == et(2026, 12, 16, 19)  # not "now" itself
    assert C.short_slot(MP, et(2026, 12, 16, 19), et(2026, 12, 17, 18, 59, 59), zero) == et(2026, 12, 17, 19)


# --- PB-3: one YouTube call, carrying the picked slot; stored times untouched -------------------


async def test_one_youtube_call_with_the_picked_slot(env, clock, calendar_on_the_hour):  # noqa: F811
    clock["now"] = et(2026, 12, 14, 18, 30)  # Monday, 30 min before the slot
    ch = await env.channel()
    old = await env.video(ch, youtube_video_id="old1", scheduled_publish_at=et(2026, 12, 11, 19),
                          state=VideoState.UPLOADED)
    new = await env.video(ch)
    await uploader.upload_video_by_id(new)
    assert len(env.uploads) == 1
    assert publish_at(env.uploads[0]) == et(2026, 12, 16, 19)  # Monday's slot is inside the lead: Wednesday
    assert (await env.get(new)).scheduled_publish_at.replace(tzinfo=timezone.utc) == et(2026, 12, 16, 19)
    assert (await env.get(old)).scheduled_publish_at.replace(tzinfo=timezone.utc) == et(2026, 12, 11, 19)
