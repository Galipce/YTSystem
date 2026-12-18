"""Spec 0024 (Requirement 9, AC-11, AC-12, AC-13) - the audio-language backfill: English only on
videos that declare none, the live snippet resent unchanged (a Studio-edited title included),
at most 100 videos per channel per Pacific day, never below the 7,000-unit floor, and a second
run changes nothing. YouTube and redis are fakes; the client's real request body is checked
through a mock transport."""

import contextlib
import json
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from shared import audio_backfill as ab
from shared.models import Channel
from shared.youtube_client import YouTubeClient


class FakeRedis:
    def __init__(self):
        self.data = {}

    async def get(self, key):
        return self.data.get(key)

    async def incr(self, key):
        self.data[key] = int(self.data.get(key, 0)) + 1
        return self.data[key]

    async def expire(self, key, seconds):
        return True


class FakeYouTube:
    """Live snippets by video ID; every update costs 50 units like the real call."""

    def __init__(self, snippets, remaining=10_000):
        self.snippets = snippets
        self.remaining = remaining
        self.updates = []

    async def remaining_quota(self):
        return self.remaining

    async def list_upload_ids(self):
        return list(self.snippets)

    async def get_video_snippets(self, ids):
        return {i: dict(self.snippets[i]) for i in ids if i in self.snippets}

    async def set_audio_language(self, video_id, snippet, language="en"):
        assert self.remaining - 50 >= 7000, "the floor was crossed"
        self.remaining -= 50
        self.updates.append((video_id, dict(snippet), language))
        self.snippets[video_id] = {**snippet, "defaultAudioLanguage": language}


def snippet(i, **over):
    out = {"title": f"Title {i}", "description": f"Description {i}", "tags": ["a", "b"], "categoryId": "27",
           "defaultLanguage": "en", "channelId": "UC1", "publishedAt": "2026-09-01T00:00:00Z"}
    out.update(over)
    return out


def counter(redis, at=datetime(2026, 12, 20, 19, 0, tzinfo=timezone.utc)):
    return ab.DayCounter(redis, "ch1", now=lambda: at)


async def test_only_videos_without_an_audio_language_get_english():
    yt = FakeYouTube({"a": snippet("a"), "b": snippet("b", defaultAudioLanguage="en"),
                      "c": snippet("c", defaultAudioLanguage="tr"), "d": snippet("d")})
    result = await ab.backfill_channel(yt, counter(FakeRedis()))
    assert [u[0] for u in yt.updates] == ["a", "d"] and all(u[2] == "en" for u in yt.updates)
    assert (result.updated, result.already_set, result.left, result.stopped) == (2, 2, 0, None)
    assert all(s.get("defaultAudioLanguage") for s in yt.snippets.values())  # AC-11: every video declares one


async def test_the_live_snippet_is_resent_as_read_including_a_studio_title():
    studio = snippet("s", title="Title the owner changed in Studio", tags=["owner", "tags"])
    yt = FakeYouTube({"s": studio})
    await ab.backfill_channel(yt, counter(FakeRedis()))
    [(vid, sent, language)] = yt.updates
    assert sent["title"] == "Title the owner changed in Studio" and sent["tags"] == ["owner", "tags"]
    assert {k: sent[k] for k in ("description", "categoryId", "defaultLanguage")} == {
        "description": "Description s", "categoryId": "27", "defaultLanguage": "en"}


async def test_a_second_run_changes_nothing():
    yt = FakeYouTube({f"v{i}": snippet(i) for i in range(5)})
    redis = FakeRedis()
    await ab.backfill_channel(yt, counter(redis))
    before = len(yt.updates)
    result = await ab.backfill_channel(yt, counter(redis, datetime(2026, 12, 21, 19, tzinfo=timezone.utc)))
    assert len(yt.updates) == before == 5 and result.updated == 0 and result.left == 0


async def test_at_most_100_videos_per_channel_per_pacific_day():
    yt = FakeYouTube({f"v{i}": snippet(i) for i in range(150)}, remaining=100_000)
    redis = FakeRedis()
    day = datetime(2026, 12, 20, 19, tzinfo=timezone.utc)
    result = await ab.backfill_channel(yt, counter(redis, day))
    assert (result.updated, result.left, result.stopped) == (100, 50, "daily cap")
    # later the same Pacific day (07:00 UTC next morning is still 23:00 the day before in LA)
    again = await ab.backfill_channel(yt, counter(redis, day + timedelta(hours=12)))
    assert again.updated == 0 and again.stopped == "daily cap" and len(yt.updates) == 100
    nextday = await ab.backfill_channel(yt, counter(redis, day + timedelta(days=1)))
    assert nextday.updated == 50 and len(yt.updates) == 150


@pytest.mark.parametrize("remaining, updates", [(7050, 1), (7049, 0), (7100, 2), (7000, 0)])
async def test_the_floor_of_7000_units_is_never_crossed(remaining, updates):
    yt = FakeYouTube({f"v{i}": snippet(i) for i in range(5)}, remaining=remaining)
    result = await ab.backfill_channel(yt, counter(FakeRedis()))
    assert len(yt.updates) == updates and yt.remaining >= 7000
    assert result.stopped == "quota floor"
    assert ab.may_update(7050) and not ab.may_update(7049)


async def test_the_client_sends_the_full_snippet_and_only_adds_the_audio_language(monkeypatch):
    client = object.__new__(YouTubeClient)
    consumed = []

    class Quota:
        async def consume(self, units):
            consumed.append(units)

    async def token():
        return "tok"

    client._quota, client._get_access_token, client._proxy = Quota(), token, None
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={})

    real = httpx.AsyncClient
    monkeypatch.setattr("shared.youtube_client.httpx.AsyncClient",
                        lambda *a, **k: real(*a, **{**k, "transport": httpx.MockTransport(handler)}))
    await client.set_audio_language("v1", snippet(1, title="Studio title"))
    body = json.loads(seen[0].content)
    assert seen[0].method == "PUT" and seen[0].url.params["part"] == "snippet" and consumed == [50]
    assert body == {"id": "v1", "snippet": {"title": "Studio title", "description": "Description 1",
                                            "tags": ["a", "b"], "categoryId": "27", "defaultLanguage": "en",
                                            "defaultAudioLanguage": "en"}}
    # a snippet without tags or default language is resent without them, never with ours
    await client.set_audio_language("v2", {"title": "T", "description": "D", "categoryId": "22"})
    assert json.loads(seen[1].content)["snippet"] == {"title": "T", "description": "D", "categoryId": "22",
                                                      "defaultAudioLanguage": "en"}


async def test_run_goes_on_after_a_channel_fails(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'b.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Channel.__table__.create)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        for slug in ("delta_ledger", "mind_patterns", "paused"):
            s.add(Channel(id=uuid.uuid4(), slug=slug, name=slug, niche="n",
                          status="paused" if slug == "paused" else "active", youtube_refresh_token="r"))
        await s.commit()

    @contextlib.asynccontextmanager
    async def session():
        async with factory() as s:
            yield s

    mp = FakeYouTube({"m1": snippet("m1")})

    class Broken(FakeYouTube):
        async def list_upload_ids(self):
            raise RuntimeError("token revoked")

    clients = {"delta_ledger": Broken({}), "mind_patterns": mp}
    out = await ab.run(session_factory=session, client_factory=lambda ch: clients[ch.slug], redis=FakeRedis())
    assert "token revoked" in out["delta_ledger"] and out["mind_patterns"].updated == 1
    assert "paused" not in out
    await engine.dispose()


async def test_the_scheduler_runs_it_daily_and_never_raises(monkeypatch):
    from scheduler import main as scheduler

    async def boom():
        raise RuntimeError("boom")

    monkeypatch.setattr(scheduler.audio_backfill, "run", boom)
    await scheduler.run_audio_backfill(None)
    job = next(j for j in scheduler.WorkerSettings.cron_jobs if j.name == "cron:run_audio_backfill")
    assert job.hour == {11} and job.minute == {0}


def test_the_floor_keeps_a_full_day_of_uploads():
    """Review round 1 M-1: the floor covers every upload a channel may make in one day - two
    long-form videos (insert, localizations, thumbnail, two playlist adds) and their Shorts (insert,
    "all episodes" add) - so the backfill and the channel changes never make an upload fail
    (review round 2 I-1: the itemisation follows services/uploader's real calls)."""
    from shared.config import settings

    assert ab.LONG_FORM_UPLOAD_COST == 1600 + 50 + 50 + 2 * 50
    assert ab.SHORT_UPLOAD_COST == 1600 + 50
    assert settings.daily_review_limit <= ab.UPLOADS_PER_DAY
    assert ab.QUOTA_FLOOR == 7000
    assert ab.QUOTA_FLOOR >= settings.daily_review_limit * (ab.LONG_FORM_UPLOAD_COST + ab.SHORT_UPLOAD_COST)
