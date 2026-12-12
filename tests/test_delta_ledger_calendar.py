"""Spec 0017, AC-11 — Delta Ledger's calendar: long-form uploads on Tuesday/Thursday 19:00 New
York time (also across a daylight-saving change), each Short the day after at 19:00, and no fourth
long-form video starts while 3 are scheduled ahead. Spec 0015's mechanism, Delta Ledger's file.

The uploader runs on tests/test_uploader_calendar.py's harness, the production hold on
tests/test_daily_production.py's; YouTube and arq are faked."""

import logging
from datetime import datetime, timedelta, timezone

from services.uploader import generator as uploader
from shared import calendar as C
from tests.conftest import on_the_hour
from tests.test_daily_production import NOW as PRODUCTION_NOW
from tests.test_daily_production import _scheduled, db, trigger  # noqa: F401 - the fixture
from tests.test_uploader_calendar import env, et, publish_at  # noqa: F401 - the fixture

assert db and env

DL = on_the_hour("delta_ledger")  # plan 0019, R-1: the calendar as it shipped
ET = C.TIMEZONE


def local(y, m, d, h):
    return datetime(y, m, d, h, 0, tzinfo=ET)


def test_delta_ledger_calendar_is_the_specs():
    # Plan 0019, R-1: the real file since spec 0019 - 12:00, minutes within 0-45.
    # Spec 0022 (plan R-1): every day at 12:00, the Short the same day at 11:00.
    assert C.load_calendar("delta_ledger") == C.Calendar(frozenset(range(7)), 12, 0, 45, shorts_hour=11)


def test_tue_thu_slots_across_dst():
    # Thursday 29 Oct (EDT) -> Tuesday 3 Nov (EST): still 19:00 New York, 00:00 UTC.
    slot = C.next_long_form_slot(DL, local(2026, 10, 29, 19), local(2026, 10, 29, 19))
    assert slot == datetime(2026, 11, 4, 0, 0, tzinfo=timezone.utc)
    assert slot.astimezone(ET).hour == 19 and slot.astimezone(ET).weekday() == 1
    # Thursday 11 Mar 2027 (EST) -> Tuesday 16 Mar (EDT): 23:00 UTC.
    slot = C.next_long_form_slot(DL, local(2027, 3, 11, 19), local(2027, 3, 11, 19))
    assert slot == datetime(2027, 3, 16, 23, 0, tzinfo=timezone.utc)
    # Tuesday -> Thursday, never Monday/Wednesday/Friday.
    assert C.next_long_form_slot(DL, local(2026, 12, 15, 19), local(2026, 12, 14, 9)) == local(2026, 12, 17, 19)


async def test_long_form_uploads_take_tue_thu_slots(env, calendar_on_the_hour):
    # The harness clock: Thursday 10 Dec 2026, 12:00 New York.
    ch = await env.channel("delta_ledger")
    for _ in range(3):
        await uploader.upload_video_by_id(await env.video(ch))
    assert [publish_at(m) for m in env.uploads] == [et(2026, 12, 10, 19), et(2026, 12, 15, 19), et(2026, 12, 17, 19)]


async def test_short_next_day(env, calendar_on_the_hour):
    ch = await env.channel("delta_ledger")
    video_id = await env.video(ch)
    await uploader.upload_video_by_id(video_id)
    await uploader.upload_shorts_by_id(video_id)
    assert [publish_at(m) for m in env.uploads] == [et(2026, 12, 10, 19), et(2026, 12, 11, 19)]  # Thu -> Fri 19:00
    assert C.short_slot(DL, local(2026, 12, 15, 19), local(2026, 12, 14, 9)) == local(2026, 12, 16, 19)  # Tue -> Wed


async def test_fourth_long_form_held(db, caplog):
    ch = await db.channel("delta_ledger")
    await _scheduled(db, ch, 2, PRODUCTION_NOW + timedelta(days=2))
    assert await trigger(ch) == 1  # 2 ahead: room for one more
    db.enqueued.clear()
    await _scheduled(db, ch, 1, PRODUCTION_NOW + timedelta(days=4))
    with caplog.at_level(logging.INFO, logger="shared.queue"):
        assert await trigger(ch) == 0  # 3 ahead: the fourth does not start
    assert "scheduled ahead: 3 long-form videos not yet public, limit 3" in caplog.text
