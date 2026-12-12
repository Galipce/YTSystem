"""Spec 0022 — every channel publishes one long-form and one Short a day; the Short comes out the
same day, one hour before its own long-form (Mind Patterns 18:MM / 19:MM, Delta Ledger 11:MM /
12:MM New York, MM the day's minute 0-45). A long-form day is picked only when its Short's slot is
far enough ahead too. A calendar without `shorts_hour` gives exactly the slots it gave before.

The uploader runs on tests/test_uploader_calendar.py's harness (clock: Thursday 10 Dec 2026, 12:00
New York, lead 60 minutes); the reminder on tests/test_related_video.py's."""

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

from services.uploader import generator as uploader
from shared import calendar as C
from shared.models import Video, VideoState
from tests.test_related_video import NOW as REAL_NOW
from tests.test_related_video import env as related_env  # noqa: F401 - the fixture
from tests.test_related_video import page, remind
from tests.test_uploader_calendar import env, publish_at  # noqa: F401 - the fixture

ET = C.TIMEZONE
MP = C.load_calendar("mind_patterns")
DL = C.load_calendar("delta_ledger")
LEAD = timedelta(minutes=60)


def et(y, m, d, h, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=ET)


def local(dt):
    return dt.astimezone(ET)


def minute(cal, day):
    """The day's minute: a long-form slot and its same-day Short share it."""
    return C.slot_minute(day, cal.hour, cal.minute_window, cal.slug)


# --- CB-1: the calendar files ---------------------------------------------------------------------


def test_shipped_calendars_are_daily():
    every_day = frozenset(range(7))
    assert (MP.weekdays, MP.hour, MP.shorts_hour, MP.shorts_offset_days, MP.minute_window) == (every_day, 19, 18, 0, 45)
    assert (DL.weekdays, DL.hour, DL.shorts_hour, DL.shorts_offset_days, DL.minute_window) == (every_day, 12, 11, 0, 45)


def _calendar(tmp_path, text):
    folder = tmp_path / "config" / "channels" / "x"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "calendar.yaml").write_text(text)
    return C.load_calendar("x", tmp_path)


@pytest.mark.parametrize("text, field", [
    ("long_form: {weekdays: [mon], hour: 19}\nshorts_offset_days: 0\nshorts_hour: 24\n", "shorts_hour"),
    ("long_form: {weekdays: [mon], hour: 19}\nshorts_offset_days: 1\nshorts_hour: -1\n", "shorts_hour"),
    ("long_form: {weekdays: [mon], hour: 19}\nshorts_offset_days: 0\nshorts_hour: 19\n", "shorts_hour"),  # not before
    ("long_form: {weekdays: [mon], hour: 19}\nshorts_offset_days: 0\nshorts_hour: 20\n", "shorts_hour"),  # after
    ("long_form: {weekdays: [mon], hour: 19}\nshorts_offset_days: 0\n", "shorts_hour"),  # same moment as the long-form
    ("long_form: {weekdays: [mon], hour: 19}\nshorts_offset_days: -1\n", "shorts_offset_days"),
])
def test_shorts_hour_validation(tmp_path, text, field):
    with pytest.raises(ValueError, match=field) as raised:
        _calendar(tmp_path, text)
    assert "calendar.yaml" in str(raised.value)


def test_shorts_hour_accepted(tmp_path):
    cal = _calendar(tmp_path, "long_form: {weekdays: [mon], hour: 19}\nshorts_offset_days: 0\nshorts_hour: 18\n")
    assert (cal.shorts_hour, cal.shorts_offset_days) == (18, 0)
    # A Short a day later may take any hour, also a later one.
    cal = _calendar(tmp_path, "long_form: {weekdays: [mon], hour: 7}\nshorts_offset_days: 1\nshorts_hour: 20\n")
    assert (cal.shorts_hour, cal.shorts_offset_days) == (20, 1)


# --- PB-1: without shorts_hour nothing changes -----------------------------------------------------


def _old_next_long_form_slot(cal, latest, now, lead):
    """Spec 0019's rule, written out: the first calendar day after the furthest slot, far enough."""
    floor = max(latest, now) if latest is not None else now
    day = local(floor).date()
    while True:
        slot = datetime(day.year, day.month, day.day, cal.hour, minute(cal, day), tzinfo=ET)
        if (day.weekday() in cal.weekdays and slot > now and slot >= now + lead
                and (latest is None or slot.replace(minute=0) > latest)):
            return slot
        day += timedelta(days=1)


def test_no_shorts_hour_is_unchanged():
    for old in (C.Calendar(frozenset({0, 2, 4}), 19, 1, 45, "mind_patterns"),
                C.Calendar(frozenset({1, 3}), 12, 1, 45, "delta_ledger"),
                C.Calendar(frozenset({1, 3}), 19, 1, 0)):
        start, latest = et(2026, 12, 14, 0), None
        for step in range(0, 14 * 24 * 4):  # every 15 minutes for two weeks
            t = start + timedelta(minutes=15 * step)
            slot = C.next_long_form_slot(old, latest, t, LEAD)
            assert slot == _old_next_long_form_slot(old, latest, t, LEAD)
            short = local(C.short_slot(old, slot, t, LEAD))
            day = local(slot).date() + timedelta(days=1)
            assert short == et(day.year, day.month, day.day, old.hour, minute(old, day))  # the day after, same hour
            if step % 96 == 0:
                latest = slot


# --- CB-2: a long-form every day -------------------------------------------------------------------


def test_consecutive_days_both_channels():
    now = et(2026, 12, 14, 9)  # Monday morning
    for cal in (MP, DL):
        latest, seen = None, []
        for _ in range(10):
            latest = C.next_long_form_slot(cal, latest, now, LEAD)
            seen.append(local(latest))
        assert [s.date() for s in seen] == [date(2026, 12, 14) + timedelta(days=i) for i in range(10)]
        assert all(s.hour == cal.hour and s.minute == minute(cal, s.date()) <= 45 for s in seen)


def test_daily_slots_across_dst():
    for cal in (MP, DL):
        # Saturday 31 Oct (EDT) -> Sunday 1 Nov (EST) -> Monday; Saturday 13 Mar 2027 (EST) -> Sunday (EDT).
        for latest, expected_day in ((et(2026, 10, 31, cal.hour), date(2026, 11, 1)),
                                     (et(2026, 11, 1, cal.hour), date(2026, 11, 2)),
                                     (et(2027, 3, 13, cal.hour), date(2027, 3, 14))):
            slot = local(C.next_long_form_slot(cal, latest, latest, LEAD))
            assert slot.date() == expected_day and slot.hour == cal.hour  # local hour kept
            short = local(C.short_slot(cal, slot, latest, LEAD))
            assert short.date() == expected_day and short.hour == cal.shorts_hour


async def test_uploads_fill_consecutive_days(env):
    # Thursday 12:00 New York: Mind Patterns tonight (its Short 18:xx is 6 h ahead), then Fri, Sat.
    ch = await env.channel("mind_patterns")
    videos = [await env.video(ch) for _ in range(3)]
    for video_id in videos:
        await uploader.upload_video_by_id(video_id)
    longs = [local(publish_at(m)) for m in env.uploads]
    assert [s.date() for s in longs] == [date(2026, 12, 10), date(2026, 12, 11), date(2026, 12, 12)]
    assert all(s.hour == 19 for s in longs)
    for video_id in videos:
        await uploader.upload_shorts_by_id(video_id)
    shorts = [local(publish_at(m)) for m in env.uploads[3:]]
    assert [long - short for long, short in zip(longs, shorts)] == [timedelta(hours=1)] * 3


# --- CB-3: the Short the same day, one hour before ---------------------------------------------------


def test_short_same_day_one_hour_before():
    day = date(2026, 12, 16)
    for cal, short_hour in ((MP, 18), (DL, 11)):
        long_at = et(day.year, day.month, day.day, cal.hour, minute(cal, day))
        short = local(C.short_slot(cal, long_at, et(2026, 12, 15, 9), LEAD))
        assert short == et(2026, 12, 16, short_hour, minute(cal, day))
        assert long_at - short == timedelta(hours=1)


def test_late_short_takes_next_day():
    # Its long-form was on Wednesday 9 Dec; the Short is uploaded on Thursday 20:00 - Friday's Short slot.
    wed = date(2026, 12, 9)
    long_at = et(2026, 12, 9, 19, minute(MP, wed))
    fri = date(2026, 12, 11)
    assert local(C.short_slot(MP, long_at, et(2026, 12, 10, 20), LEAD)) == et(2026, 12, 11, 18, minute(MP, fri))
    # Uploaded at Thursday 17:00 with Thursday's Short slot 18:MM: that one is taken if far enough.
    thu = date(2026, 12, 10)
    now = et(2026, 12, 10, 18, minute(MP, thu)) - LEAD
    assert local(C.short_slot(MP, long_at, now, LEAD)) == et(2026, 12, 10, 18, minute(MP, thu))
    assert local(C.short_slot(MP, long_at, now + timedelta(seconds=1), LEAD)).date() == fri


async def test_short_upload_one_hour_before_its_long_form(env):
    ch = await env.channel("delta_ledger")
    video_id = await env.video(ch)
    await uploader.upload_video_by_id(video_id)  # Thursday 12:00 New York: today's 12:xx is too close
    await uploader.upload_shorts_by_id(video_id)
    long_at, short_at = (local(publish_at(m)) for m in env.uploads)
    assert long_at.date() == short_at.date() == date(2026, 12, 11)  # Friday
    assert (long_at.hour, short_at.hour) == (12, 11) and long_at - short_at == timedelta(hours=1)
    stored = await env.get(video_id)
    assert stored.shorts_scheduled_publish_at.replace(tzinfo=timezone.utc) == short_at


# --- CB-4: the Short's slot decides the long-form's day ----------------------------------------------


def test_long_form_day_waits_for_its_short():
    day = date(2026, 12, 14)
    mm = minute(MP, day)
    short_today = et(2026, 12, 14, 18, mm)
    room = LEAD + timedelta(minutes=15)  # review r1, L-1: the lead plus the upload margin
    assert C.SHORT_UPLOAD_MARGIN == timedelta(minutes=15)
    # Exactly lead + 15 minutes before today's Short: today (the long-form is 2 h 15 ahead).
    assert local(C.next_long_form_slot(MP, None, short_today - room, LEAD)).date() == day
    # One second later, or 45 minutes before today's Short: tomorrow.
    for before in (room - timedelta(seconds=1), LEAD, timedelta(minutes=45)):
        slot = local(C.next_long_form_slot(MP, None, short_today - before, LEAD))
        assert slot.date() == day + timedelta(days=1)
    # Every pick over two weeks leaves its own same-day Short far enough ahead and before it - also
    # when the Short is picked up to 15 minutes after its long-form (the button's second upload).
    for cal in (MP, DL):
        start = et(2026, 12, 14, 0)
        for step in range(0, 14 * 24 * 4):
            t = start + timedelta(minutes=15 * step)
            long_at = C.next_long_form_slot(cal, None, t, LEAD)
            for later in (timedelta(0), timedelta(minutes=2), timedelta(minutes=15)):
                short = C.short_slot(cal, long_at, t + later, LEAD)
                assert short >= t + later + LEAD and long_at - short == timedelta(hours=1)


@pytest.mark.parametrize("before_short, upload_takes, expected_day", [
    (timedelta(minutes=75), timedelta(minutes=15), date(2026, 12, 10)),  # exactly lead + margin: today
    (timedelta(minutes=61), timedelta(minutes=2), date(2026, 12, 11)),   # inside the margin: tomorrow
])
async def test_button_near_the_boundary_keeps_the_short_before_its_long_form(
        env, monkeypatch, before_short, upload_takes, expected_day):
    # Review r1, L-1: the button uploads the long-form, then the Short - minutes later. Without the
    # margin, a click 61 minutes before today's Short slot gave the long-form today and pushed its
    # Short to tomorrow, after it. Now both land on one day, the Short an hour before.
    day = date(2026, 12, 10)
    short_today = et(2026, 12, 10, 11, minute(DL, day))
    click = short_today - before_short

    def at(moment):
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                utc = moment.astimezone(timezone.utc)
                return utc.astimezone(tz) if tz else utc.replace(tzinfo=None)
        monkeypatch.setattr(uploader, "datetime", Clock)

    ch = await env.channel("delta_ledger")
    video_id = await env.video(ch)
    at(click)
    await uploader.upload_video_by_id(video_id)
    at(click + upload_takes)  # the long-form upload took this long
    await uploader.upload_shorts_by_id(video_id)
    long_at, short_at = (local(publish_at(m)) for m in env.uploads)
    assert long_at.date() == short_at.date() == expected_day
    assert long_at - short_at == timedelta(hours=1)


# --- PB-4: the reminder waits for the long-form ------------------------------------------------------


async def test_reminder_waits_for_the_long_form(related_env):
    async with related_env.factory() as s:
        from shared.models import Channel

        ch = Channel(id=uuid.uuid4(), slug="mind_patterns", name="Mind Patterns", niche="p", status="active")
        s.add(ch)
        v = Video(id=uuid.uuid4(), channel="c", channel_id=ch.id, niche="n", state=VideoState.UPLOADED,
                  title="Sunk Cost Fallacy", youtube_video_id="LONG1", shorts_youtube_video_id="SHORT1",
                  shorts_scheduled_publish_at=REAL_NOW - timedelta(minutes=30),  # the Short public
                  scheduled_publish_at=REAL_NOW + timedelta(minutes=30),  # its long-form an hour later
                  related_video="pending", created_at=REAL_NOW, updated_at=REAL_NOW)
        s.add(v)
        await s.commit()
    assert await remind() == 0 and related_env.sent == []
    assert "No Shorts waiting for a related video." in page(related_env).text
    assert await remind(REAL_NOW + timedelta(minutes=31)) == 1  # the long-form is public now
