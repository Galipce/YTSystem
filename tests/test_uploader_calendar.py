"""Spec 0015 — the uploader on a calendar channel: the long-form takes the next calendar slot,
its Short follows it a day later, a Short never goes out before its long-form, and every Short
uploaded from now on is marked for the "Related video" reminder.

Real SQL against aiosqlite (channels, videos, state_transitions); YouTube, Telegram, the
metadata checks and playlists are faked - they have their own tests."""

import contextlib
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from services.uploader import generator as uploader
from shared.calendar import TIMEZONE as ET
from shared.models import Channel, StateTransition, Video, VideoState

NOW = datetime(2026, 12, 10, 17, 0, tzinfo=timezone.utc)  # Thursday 12:00 ET


def et(y, m, d, h):
    """New York local time, as UTC: the uploader stores UTC, and SQLite keeps a datetime's wall
    time without its zone, so rows the test writes must be UTC too."""
    return datetime(y, m, d, h, 0, tzinfo=ET).astimezone(timezone.utc)


class FixedDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW.astimezone(tz) if tz else NOW.replace(tzinfo=None)


class Harness:
    def __init__(self, factory):
        self.factory = factory
        self.uploads = []  # the metadata each YouTube upload received
        self.alerts = []

    @contextlib.asynccontextmanager
    async def session(self):
        async with self.factory() as s:
            yield s

    async def channel(self, slug="mind_patterns"):
        async with self.factory() as s:
            ch = Channel(id=uuid.uuid4(), slug=slug, name=slug, niche="psychology", status="active")
            s.add(ch)
            await s.commit()
            return ch.id

    async def video(self, channel_id, **extra):
        async with self.factory() as s:
            v = Video(id=uuid.uuid4(), channel="c", channel_id=channel_id, niche="n", state=extra.pop("state", VideoState.APPROVED),
                      title="Sunk Cost Fallacy: Why You Stay", video_path="v.mp4", thumbnail_path="t.jpg",
                      shorts_video_path="s.mp4", shorts_segment="You stayed because you paid.",
                      metadata_titles=[{"text": "Sunk Cost Fallacy: Why You Stay"}], metadata_description="d",
                      metadata_tags=["psychology"], created_at=NOW - timedelta(days=1),
                      updated_at=NOW - timedelta(days=1), **extra)
            s.add(v)
            await s.commit()
            return v.id

    async def get(self, video_id):
        async with self.factory() as s:
            return await s.get(Video, video_id)

    async def reasons(self, video_id):
        async with self.factory() as s:
            rows = await s.execute(select(StateTransition.reason).where(StateTransition.video_id == video_id))
            return list(rows.scalars())


@pytest.fixture
async def env(tmp_path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'upload.db'}")
    async with engine.begin() as conn:
        for table in (Channel.__table__, Video.__table__, StateTransition.__table__):
            await conn.run_sync(table.create)
    h = Harness(async_sessionmaker(engine, expire_on_commit=False))
    for name in ("v.mp4", "t.jpg", "s.mp4"):
        (tmp_path / name).write_bytes(b"x")

    class FakeYouTube:
        def __init__(self, channel):
            pass

        async def upload_video(self, data, metadata):
            h.uploads.append(metadata)
            return f"yt{len(h.uploads)}"

        async def set_video_thumbnail(self, *a):
            return None

        async def update_video_localizations(self, *a):
            return None

    async def alert(text):
        h.alerts.append(text)
        return True

    async def no_concept(session, video):
        return None

    async def no_playlist(*a, **k):
        return None

    monkeypatch.setattr(uploader, "get_session", h.session)
    monkeypatch.setattr(uploader, "YouTubeClient", FakeYouTube)
    monkeypatch.setattr(uploader, "notify_telegram", alert)
    monkeypatch.setattr(uploader, "_upload_breaks", lambda video, concept: [])
    monkeypatch.setattr(uploader, "_topic_concept", no_concept)
    monkeypatch.setattr(uploader, "_add_to_playlist", no_playlist)
    monkeypatch.setattr(uploader, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(uploader, "datetime", FixedDatetime)
    yield h
    await engine.dispose()


def publish_at(metadata):
    return datetime.fromisoformat(metadata["status"]["publishAt"].replace("Z", "+00:00"))


# --- AC-1: the long-form takes the calendar slot ---------------------------------------------


async def test_long_form_upload_takes_the_calendar_slot(env, calendar_on_the_hour):
    ch = await env.channel()
    first, second = await env.video(ch), await env.video(ch)
    await uploader.upload_video_by_id(first)
    await uploader.upload_video_by_id(second)
    slots = [publish_at(m) for m in env.uploads]
    assert slots == [et(2026, 12, 11, 19), et(2026, 12, 14, 19)]  # Friday, then Monday - never Thursday
    stored = await env.get(second)
    assert stored.scheduled_publish_at.replace(tzinfo=timezone.utc) == et(2026, 12, 14, 19)
    assert stored.state == VideoState.UPLOADED


# --- AC-3 / AC-6: the Short follows its long-form and links it ---------------------------------


async def test_short_upload_follows_its_long_form(env, calendar_on_the_hour):
    ch = await env.channel()
    video_id = await env.video(ch)
    await uploader.upload_video_by_id(video_id)  # Friday 19:00 ET
    await uploader.upload_shorts_by_id(video_id)
    assert publish_at(env.uploads[1]) == et(2026, 12, 12, 19)  # Saturday 19:00 ET
    stored = await env.get(video_id)
    assert stored.shorts_youtube_video_id == "yt2" and stored.related_video == "pending"


async def test_late_short_takes_the_next_short_day(env, calendar_on_the_hour):
    ch = await env.channel()
    video_id = await env.video(ch, youtube_video_id="old1", scheduled_publish_at=et(2026, 12, 7, 19),
                               state=VideoState.UPLOADED)  # Monday's long-form; Tuesday has passed
    await uploader.upload_shorts_by_id(video_id)
    assert publish_at(env.uploads[0]) == et(2026, 12, 10, 19)  # the next Short day after Thursday noon: tonight


async def test_short_description_links_its_long_form(env):
    ch = await env.channel()
    video_id = await env.video(ch)
    long_form_id = await uploader.upload_video_by_id(video_id)
    await uploader.upload_shorts_by_id(video_id)
    description = env.uploads[1]["snippet"]["description"]
    assert description.endswith(f"\n\nFull video: https://youtube.com/watch?v={long_form_id}\n\n#Shorts")


# --- AC-4: no Short before its long-form ------------------------------------------------------


async def test_short_without_long_form_never_reaches_youtube(env):
    ch = await env.channel()
    video_id = await env.video(ch)
    with pytest.raises(uploader.ShortWithoutLongForm, match="not on YouTube yet"):
        await uploader.upload_shorts_by_id(video_id)
    assert env.uploads == []
    stored = await env.get(video_id)
    assert stored.state == VideoState.APPROVED and stored.shorts_youtube_video_id is None
    assert stored.metadata_validation is None  # not blocked: the long-form can still go out
    assert any("Shorts upload stopped" in r and "not on YouTube yet" in r for r in await env.reasons(video_id))
    assert env.alerts and "stopped before YouTube" in env.alerts[0]
    await uploader.upload_video_by_id(video_id)  # the long-form is not held by it
    assert len(env.uploads) == 1


# --- AC-5: a channel without a calendar keeps its daily slots -----------------------------------


async def test_channel_without_calendar_keeps_daily_slots(env, delta_ledger_without_calendar):
    ch = await env.channel("delta_ledger")
    first, second = await env.video(ch), await env.video(ch)
    for video_id in (first, second):
        await uploader.upload_shorts_by_id(video_id)  # no calendar: a Short may go out on its own
        await uploader.upload_video_by_id(video_id)
    long_slots = [publish_at(m) for m in env.uploads[1::2]]
    short_slots = [publish_at(m) for m in env.uploads[0::2]]
    assert long_slots == [et(2026, 12, 11, 7), et(2026, 12, 12, 7)]   # every day at Delta Ledger's 07:00
    assert short_slots == [et(2026, 12, 11, 7), et(2026, 12, 12, 7)]
    # Review r1, L-1: a Short uploaded before its long-form is never reminded (no long-form to point at).
    assert (await env.get(first)).related_video is None


async def test_short_after_its_long_form_is_marked_without_a_calendar(env):
    ch = await env.channel("delta_ledger")
    video_id = await env.video(ch)
    await uploader.upload_video_by_id(video_id)
    await uploader.upload_shorts_by_id(video_id)
    assert (await env.get(video_id)).related_video == "pending"


# --- AC-10: nothing already uploaded is touched -------------------------------------------------


async def test_migration_leaves_existing_rows_uncovered(env, calendar_on_the_hour):
    ch = await env.channel()
    old = await env.video(ch, youtube_video_id="old1", scheduled_publish_at=et(2026, 12, 8, 19),
                          shorts_youtube_video_id="olds", shorts_scheduled_publish_at=et(2026, 12, 9, 19),
                          state=VideoState.UPLOADED)
    new = await env.video(ch)
    await uploader.upload_video_by_id(new)
    stored = await env.get(old)
    assert stored.related_video is None
    assert stored.scheduled_publish_at.replace(tzinfo=timezone.utc) == et(2026, 12, 8, 19)
    assert len(env.uploads) == 1  # only the new video went to YouTube
    assert publish_at(env.uploads[0]) == et(2026, 12, 11, 19)  # after the furthest slot already taken


async def test_dashboard_names_why_the_short_did_not_go_out(env, monkeypatch):
    """Review r1, L-2: AC-4's "the dashboard response names the reason", through the real route
    and the real uploader (only YouTube, Telegram and the clock are fakes)."""
    from urllib.parse import unquote_plus

    from fastapi.testclient import TestClient

    import dashboard.app.main as dashboard_main
    from shared.config import settings

    monkeypatch.setattr(dashboard_main, "get_session", env.session)
    monkeypatch.setattr(settings, "dashboard_username", "operator")
    monkeypatch.setattr(settings, "dashboard_password", "s3cret-Passw0rd-for-tests-xyz")
    ch = await env.channel()
    video_id = await env.video(ch)
    response = TestClient(dashboard_main.app).post(
        f"/videos/{video_id}/upload-shorts", auth=("operator", "s3cret-Passw0rd-for-tests-xyz"), follow_redirects=False
    )
    assert response.status_code == 303
    location = unquote_plus(response.headers["location"])
    assert location.startswith(f"/videos/{video_id}?error=") and "not on YouTube yet" in location
    assert env.uploads == []  # YouTube never called
    assert (await env.get(video_id)).state == VideoState.APPROVED
