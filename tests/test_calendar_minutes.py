"""Spec 0019, AC-5 and AC-8 — each channel publishes at its own hour (Mind Patterns 19:00, Delta
Ledger 12:00 New York) and a slot's minute varies within 0-45 past the hour; the days, the Short a
day after and the lead time hold as before; slots already taken stay as they are and are never
doubled on the same day. Spec 0022 (plan R-1): the shipped files are daily, each Short the same day
one hour before its long-form. The uploader runs on tests/test_uploader_calendar.py's harness."""

from datetime import date, datetime, timedelta, timezone

from services.uploader import generator as uploader
from shared import calendar as C
from shared.models import VideoState
from tests.test_uploader_calendar import env, et, publish_at  # noqa: F401 - the fixture

ET = C.TIMEZONE
MP = C.load_calendar("mind_patterns")
DL = C.load_calendar("delta_ledger")
LEAD = timedelta(minutes=60)


def local(dt):
    return dt.astimezone(ET)


def test_hours_per_channel():
    # Spec 0022 (plan 0022, R-1): every day; the Short one hour before its long-form.
    assert (MP.hour, MP.shorts_hour, MP.minute_window, MP.weekdays) == (19, 18, 45, frozenset(range(7)))
    assert (DL.hour, DL.shorts_hour, DL.minute_window, DL.weekdays) == (12, 11, 45, frozenset(range(7)))
    now = datetime(2026, 12, 14, 9, 0, tzinfo=ET)  # Monday morning
    mp, dl = local(C.next_long_form_slot(MP, None, now, LEAD)), local(C.next_long_form_slot(DL, None, now, LEAD))
    assert mp.date() == date(2026, 12, 14) and mp.hour == 19 and 0 <= mp.minute <= 45
    assert dl.date() == date(2026, 12, 14) and dl.hour == 12 and 0 <= dl.minute <= 45  # Monday too, since 0022


def test_minute_varies_within_window():
    days = [date(2026, 12, 1) + timedelta(days=i) for i in range(120)]
    minutes = [C.slot_minute(d, 19, 45) for d in days]
    assert all(0 <= m <= 45 for m in minutes)
    assert len(set(minutes)) > 10  # not always :00, not one fixed minute
    # Deterministic: the same day and hour always give the same minute.
    assert minutes == [C.slot_minute(d, 19, 45) for d in days]
    # Consecutive slots of one channel do not all share a minute.
    slots, latest = [], None
    now = datetime(2026, 12, 14, 9, 0, tzinfo=ET)
    for _ in range(6):
        latest = C.next_long_form_slot(MP, latest, now, LEAD)
        slots.append(local(latest))
    assert len({s.minute for s in slots}) > 1
    # A window of 0 is spec 0015's :00 sharp.
    assert {C.slot_minute(d, 19, 0) for d in days} == {0}


def test_lead_and_short_offset_hold_with_minutes():
    for cal in (MP, DL):
        now = datetime(2026, 12, 14, 0, 0, tzinfo=ET)
        latest = None
        for step in range(0, 14 * 24 * 4):  # every 15 minutes for two weeks
            t = now + timedelta(minutes=15 * step)
            slot = C.next_long_form_slot(cal, latest, t, LEAD)
            assert slot >= t + LEAD and local(slot).weekday() in cal.weekdays
            assert local(slot).hour == cal.hour and 0 <= local(slot).minute <= cal.minute_window
            short = C.short_slot(cal, slot, t, LEAD)
            assert short >= t + LEAD and local(short).hour == cal.shorts_hour  # spec 0022: its own hour
            # Spec 0022: the Short comes out the same day as its long-form, exactly one hour before it.
            assert local(short).date() == local(slot).date() + timedelta(days=cal.shorts_offset_days)
            assert slot - short == timedelta(hours=1)
        # Successive slots stay in order, one per calendar day.
        latest, seen = None, []
        for _ in range(8):
            latest = C.next_long_form_slot(cal, latest, now, LEAD)
            seen.append(local(latest))
        assert seen == sorted(seen) and len({s.date() for s in seen}) == len(seen)


def test_slot_taken_before_deploy_is_not_doubled_the_same_day():
    # Monday 19:00 sharp was taken before deploy; Monday 19:xx must not be given out again.
    monday = datetime(2026, 12, 14, 19, 0, tzinfo=ET)
    slot = C.next_long_form_slot(MP, monday, datetime(2026, 12, 14, 9, 0, tzinfo=ET))
    assert local(slot).date() == date(2026, 12, 15)  # Tuesday - the next day since spec 0022


async def test_uploads_take_the_new_hours(env):
    # The harness clock: Thursday 10 Dec 2026, 12:00 New York; lead time 60 minutes (default).
    mp = await env.channel("mind_patterns")
    dl = await env.channel("delta_ledger")
    await uploader.upload_video_by_id(await env.video(mp))
    await uploader.upload_video_by_id(await env.video(dl))
    mp_at, dl_at = local(publish_at(env.uploads[0])), local(publish_at(env.uploads[1]))
    # Spec 0022: every day - Mind Patterns tonight (its Short at 18:xx is still 6 h ahead), Delta
    # Ledger tomorrow (today's 12:xx is less than the lead time ahead).
    assert mp_at.date() == date(2026, 12, 10) and mp_at.hour == 19 and 0 <= mp_at.minute <= 45  # Thursday
    assert dl_at.date() == date(2026, 12, 11) and dl_at.hour == 12 and 0 <= dl_at.minute <= 45  # Friday


async def test_taken_slots_unchanged(env):
    ch = await env.channel("mind_patterns")
    old = await env.video(ch, youtube_video_id="old1", scheduled_publish_at=et(2026, 12, 11, 19),
                          state=VideoState.UPLOADED)
    await uploader.upload_video_by_id(await env.video(ch))
    stored = await env.get(old)
    assert stored.scheduled_publish_at.replace(tzinfo=timezone.utc) == et(2026, 12, 11, 19)  # untouched, :00 sharp
    new_at = local(publish_at(env.uploads[0]))
    assert new_at.date() == date(2026, 12, 12) and new_at.hour == 19  # Saturday, the day after Friday's slot (0022)


async def test_approved_before_deploy_takes_the_new_slot(env):
    # Plan A-5 (review r1, M-1): a Delta Ledger video approved before the deploy has no slot yet;
    # the uploader gives it one at upload, from the new calendar (12:00-12:45, not 19:00).
    ch = await env.channel("delta_ledger")
    approved = await env.video(ch, state=VideoState.APPROVED)
    await uploader.upload_video_by_id(approved)
    at = local(publish_at(env.uploads[0]))
    assert at.date() == date(2026, 12, 11) and at.hour == 12 and 0 <= at.minute <= 45  # every day since 0022
    stored = await env.get(approved)
    assert local(stored.scheduled_publish_at.replace(tzinfo=timezone.utc)) == at


def test_two_channels_on_one_hour_get_different_minutes():
    # Review r1, I-2: the channel is part of the minute, so a shared hour does not mean a shared minute.
    days = [date(2026, 12, 1) + timedelta(days=i) for i in range(60)]
    a = [C.slot_minute(d, 19, 45, "mind_patterns") for d in days]
    b = [C.slot_minute(d, 19, 45, "delta_ledger") for d in days]
    assert a != b and sum(x != y for x, y in zip(a, b)) > 40
    assert MP.slug == "mind_patterns" and DL.slug == "delta_ledger"
