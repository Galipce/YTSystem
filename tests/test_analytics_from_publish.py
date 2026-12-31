"""Bug (found live 2026-12-25): analytics_collector counted its +48h/+7d windows from the upload.
Videos wait on YouTube for their publish slot, up to four days, so many rows were stored before the
video was public - 0 views, never read again. The windows count from the moment each cut goes
public: the long-form's slot, and the Short's own. Real SQL on aiosqlite; YouTube and Claude are faked."""

import contextlib
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from services.analytics_collector import generator as collector
from services.performance_analyzer import generator as analyzer
from shared.models import Channel, PerformanceLesson, StateTransition, Video, VideoAnalytics, VideoState

UTC = timezone.utc


@pytest.fixture
async def env(tmp_path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'analytics.db'}")
    async with engine.begin() as conn:
        for model in (Channel, Video, StateTransition, VideoAnalytics, PerformanceLesson):
            await conn.run_sync(model.__table__.create)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    @contextlib.asynccontextmanager
    async def session():
        async with factory() as s:
            yield s

    # SQLite hands datetimes back without their zone; Postgres (timestamptz) keeps it.
    def aware(video, _context):
        for field in ("uploaded_at", "scheduled_publish_at", "shorts_scheduled_publish_at"):
            value = getattr(video, field)
            if value is not None and value.tzinfo is None:
                video.__dict__[field] = value.replace(tzinfo=UTC)

    event.listen(Video, "load", aware)

    class Env:
        pass

    e = Env()
    e.calls = []

    class FakeYouTube:
        def __init__(self, channel):
            pass

        async def get_video_analytics(self, video_id, start_date, end_date):
            e.calls.append((video_id, start_date))
            return {"views": 5}

    class FakeClaude:
        async def generate_json(self, **kwargs):
            return {"classification": "insufficient_data", "confidence": 0.5, "reasoning": "r", "suggested_action": "s"}

    for module in (collector, analyzer):
        monkeypatch.setattr(module, "get_session", session)
    monkeypatch.setattr(collector, "YouTubeClient", FakeYouTube)
    monkeypatch.setattr(analyzer, "LLMClient", FakeClaude)

    async def add(uploaded, long_slot=None, shorts_slot=None, shorts=True):
        async with factory() as s:
            channel = Channel(id=uuid.uuid4(), slug="mind_patterns", name="m", niche="n", status="active")
            video = Video(id=uuid.uuid4(), channel="m", channel_id=channel.id, niche="n", state=VideoState.UPLOADED,
                          title="t", youtube_video_id="LONG", shorts_youtube_video_id="SHORT" if shorts else None,
                          uploaded_at=uploaded, scheduled_publish_at=long_slot, shorts_scheduled_publish_at=shorts_slot)
            s.add_all([channel, video])
            await s.commit()
            return video

    def at(moment):
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return moment

        monkeypatch.setattr(collector, "datetime", Clock)

    async def rows():
        async with factory() as s:
            return set((await s.execute(select(VideoAnalytics.kind, VideoAnalytics.window))).tuples().all())

    async def state(video):
        async with factory() as s:
            return (await s.get(Video, video.id)).state

    async def store(video, kind, window="7d"):
        async with factory() as s:
            s.add(VideoAnalytics(id=uuid.uuid4(), video_id=video.id, kind=kind, window=window, views=1))
            await s.commit()

    e.add, e.at, e.rows, e.state, e.store = add, at, rows, state, store
    yield e
    event.remove(Video, "load", aware)
    await engine.dispose()


# The live case: "Pratfall Effect", uploaded 2026-12-11 20:04, public 2026-12-15 00:00 UTC.
UPLOADED = datetime(2026, 12, 11, 20, 4, tzinfo=UTC)
SLOT = datetime(2026, 12, 15, 0, 0, tzinfo=UTC)


async def test_nothing_is_stored_before_the_video_is_public_for_48_hours(env):
    await env.add(UPLOADED, SLOT, SLOT)
    for moment in (UPLOADED + timedelta(hours=49), SLOT + timedelta(hours=47)):
        env.at(moment)
        assert await collector.run_analytics_collector() == 0
    assert await env.rows() == set() and env.calls == []


async def test_both_windows_count_from_the_publish_slot(env):
    await env.add(UPLOADED, SLOT, SLOT)
    env.at(SLOT + timedelta(hours=48))
    await collector.run_analytics_collector()
    assert await env.rows() == {("long", "48h"), ("shorts", "48h")}
    env.at(SLOT + timedelta(days=7) - timedelta(minutes=1))
    assert await collector.run_analytics_collector() == 0
    env.at(SLOT + timedelta(days=7))
    await collector.run_analytics_collector()
    assert await env.rows() == {(k, w) for k in ("long", "shorts") for w in ("48h", "7d")}


async def test_the_short_counts_from_its_own_slot(env):
    await env.add(UPLOADED, SLOT, SLOT - timedelta(hours=1))
    env.at(SLOT + timedelta(hours=47, minutes=30))
    await collector.run_analytics_collector()
    assert await env.rows() == {("shorts", "48h")}


async def test_a_video_without_a_slot_counts_from_its_upload(env):
    await env.add(UPLOADED)
    env.at(UPLOADED + timedelta(hours=48))
    await collector.run_analytics_collector()
    assert await env.rows() == {("long", "48h"), ("shorts", "48h")}


async def test_the_report_starts_on_youtubes_own_day(env):
    # YouTube counts days in Pacific time: 00:00 UTC on the 15th is still the 14th there. Starting on
    # the UTC date would drop the first evening's views.
    await env.add(UPLOADED, SLOT, datetime(2026, 12, 15, 17, 0, tzinfo=UTC))
    env.at(SLOT + timedelta(days=4))
    await collector.run_analytics_collector()
    assert set(env.calls) == {("LONG", "2026-12-14"), ("SHORT", "2026-12-15")}


async def test_the_analyzer_waits_for_the_shorts_seven_days(env):
    # Judging moves the video to ANALYZED, which the collector does not read any more: judged on the
    # long-form's row alone, a Short published later would never get its +7d row.
    video = await env.add(UPLOADED, SLOT, SLOT + timedelta(days=1))
    await env.store(video, "long")
    assert await analyzer.run_performance_analyzer() == 0
    assert await env.state(video) == VideoState.UPLOADED
    await env.store(video, "shorts")
    assert await analyzer.run_performance_analyzer() == 1
    assert await env.state(video) == VideoState.ANALYZED


async def test_the_analyzer_does_not_wait_when_there_is_no_short(env):
    video = await env.add(UPLOADED, SLOT, shorts=False)
    await env.store(video, "long")
    assert await analyzer.run_performance_analyzer() == 1
    assert await env.state(video) == VideoState.ANALYZED
