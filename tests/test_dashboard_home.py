"""Spec 0034 - the home page lists what waits for the owner, and every page shares one frame.

Real SQL against aiosqlite; the real templates behind the real operator middleware."""

import contextlib
import re
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import dashboard.app.main as main
from dashboard.app import home
from shared.config import settings
from shared.models import Channel, ImageSpendMonth, LlmSpendMonth, LlmUsageDay, StateTransition, Video, VideoState

AUTH = ("operator", "s3cret-Passw0rd-for-tests-xyz")
NOW = datetime.now(timezone.utc).replace(microsecond=0)
TEMPLATES = main.BASE_DIR / "templates"


class Env:
    def __init__(self, factory):
        self.factory, self.n = factory, 0
        self.ids = {"Mind Patterns": uuid.uuid4(), "Delta Ledger": uuid.uuid4(), "Resting": uuid.uuid4()}

    @contextlib.asynccontextmanager
    async def session(self):
        async with self.factory() as s:
            yield s

    async def video(self, title, state, channel="Mind Patterns", **fields):
        self.n += 1
        v = Video(id=uuid.uuid4(), channel=channel, channel_id=self.ids[channel], niche="n", title=title, state=state,
                  **{"created_at": NOW - timedelta(days=9) + timedelta(hours=self.n), "updated_at": NOW, **fields})
        async with self.factory() as s:
            s.add(v)
            await s.commit()
        return v.id

    def page(self, path="/"):
        return TestClient(main.app).get(path, auth=AUTH)


@pytest.fixture
async def env(tmp_path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'home.db'}")
    async with engine.begin() as conn:
        for model in (Channel, Video, StateTransition, LlmUsageDay, LlmSpendMonth, ImageSpendMonth):
            await conn.run_sync(model.__table__.create)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    e = Env(factory)
    async with factory() as s:
        for name, channel_id in e.ids.items():
            s.add(Channel(id=channel_id, slug=name.lower().replace(" ", "_"), name=name, niche="n",
                          status="paused" if name == "Resting" else "active"))
        await s.commit()
    monkeypatch.setattr(main, "get_session", e.session)
    monkeypatch.setattr(settings, "dashboard_username", AUTH[0])
    monkeypatch.setattr(settings, "dashboard_password", AUTH[1])
    yield e
    await engine.dispose()


async def test_the_home_page_lists_what_waits(env):
    newer = await env.video("Second review", VideoState.PENDING_REVIEW, created_at=NOW)
    older = await env.video("First <b>review</b>", VideoState.PENDING_REVIEW)
    upload = await env.video("To upload", VideoState.APPROVED)
    public = {"youtube_video_id": "L", "shorts_youtube_video_id": "S", "scheduled_publish_at": NOW - timedelta(days=2)}
    await env.video("Needs a link", VideoState.UPLOADED, related_video="pending",
                    shorts_scheduled_publish_at=NOW - timedelta(days=1), **public)
    await env.video("Short not public", VideoState.UPLOADED, related_video="pending",
                    shorts_scheduled_publish_at=NOW + timedelta(days=9), **public)
    await env.video("Link done", VideoState.UPLOADED, related_video="set",
                    shorts_scheduled_publish_at=NOW - timedelta(days=1), **public)
    await env.video("Still cooking", VideoState.SCRIPTED)
    html = env.page().text
    tasks = html[html.index('id="tasks-h"'):html.index('id="next-h"')]
    links = re.findall(r'class="btn go" href="([^"]+)"', tasks)
    assert links == [f"/review#video-{older}", f"/review#video-{newer}", f"/videos/{upload}", "/related-videos"]
    assert "4 iş seni bekliyor" in html and "Needs a link" in tasks
    assert "First &lt;b&gt;review&lt;/b&gt;" in tasks
    for title in ("Short not public", "Link done", "Still cooking"):
        assert title not in tasks


async def test_half_uploaded_stuck_and_running_uploads(env):
    short = {"shorts_video_path": "s.mp4", "youtube_video_id": "L", "uploaded_at": NOW}
    half = await env.video("Half", VideoState.UPLOADED, **short)
    await env.video("Whole", VideoState.UPLOADED, shorts_youtube_video_id="S", **short)
    await env.video("Old half", VideoState.UPLOADED, **{**short, "uploaded_at": NOW - timedelta(days=40)})
    waited = await env.video("Waited long for its upload", VideoState.UPLOADED, **short, created_at=NOW - timedelta(days=39))
    refused = await env.video("Short refused", VideoState.UPLOADED, **short, metadata_validation={"status": "blocked", "hard": ["x"]})
    stuck = await env.video("Stuck", VideoState.APPROVED, metadata_validation={"status": "blocked", "hard": ["x"]})
    await env.video("Running", VideoState.APPROVED, claimed_at=NOW - timedelta(minutes=5))
    dead = await env.video("Stopped upload", VideoState.APPROVED, claimed_at=NOW - timedelta(minutes=31))
    got = await home.overview(env.session, NOW)
    assert ([v.id for v in got["half"]], [v.id for v in got["stuck"]], [v.id for v in got["upload"]]) == ([waited, half], [stuck], [dead])
    assert [v.id for v in got["no_short"]] == [refused]
    html = env.page().text
    assert "4 iş seni bekliyor" in html and "yüklenemez; YouTube" in html and "Short&#39;u yüklenmedi" in html
    tasks = html[html.index('id="tasks-h"'):html.index('id="next-h"')]
    assert tasks.count("onaylandı ama yüklenemez") == 1
    links = re.findall(r'class="btn go" href="([^"]+)"', tasks)
    assert links == [f"/videos/{v}" for v in (dead, waited, half, stuck)]  # the refused Short is a note, not a task


async def test_a_paused_channel_keeps_its_diagnosis_link(env):
    html = env.page().text
    assert 'href="/channels/resting/diagnosis"' in html and 'href="/channels/mind_patterns/diagnosis"' in html


async def test_an_empty_day_says_so(env):
    html = env.page().text
    assert "Bugün senden bir şey beklenmiyor" in html and "Planlanmış yayın yok" in html


async def test_channels_and_next_publications(env):
    for state in (VideoState.SCRIPTED, VideoState.SCRIPTED, VideoState.ASSEMBLED, VideoState.METADATA_READY, VideoState.REJECTED):
        await env.video("x", state)
    await env.video("Later", VideoState.UPLOADED, youtube_video_id="L", scheduled_publish_at=NOW + timedelta(days=3),
                    shorts_youtube_video_id="S", shorts_scheduled_publish_at=NOW + timedelta(days=1))
    await env.video("Gone", VideoState.UPLOADED, youtube_video_id="G", scheduled_publish_at=NOW - timedelta(days=3))
    await env.video("No upload", VideoState.APPROVED, scheduled_publish_at=NOW + timedelta(days=3))
    got = await home.overview(env.session, NOW)
    assert [line["channel"].name for line in got["lines"]] == ["Delta Ledger", "Mind Patterns"]  # active ones only
    assert [s["count"] for s in got["lines"][1]["steps"]] == [0, 2, 0, 0, 2, 0, 1]
    assert [(p["kind"], p["video"].title) for p in got["next"]] == [("Short", "Later"), ("Video", "Later")]
    assert "yarın" in env.page().text


async def test_requests_and_spend(env, monkeypatch):
    monkeypatch.setattr(settings, "claude_daily_request_cap", 100)
    async with env.factory() as s:
        s.add(LlmUsageDay(day=datetime.now(timezone.utc).strftime("%Y-%m-%d"), requests=43))
        await s.commit()
    html = env.page().text
    assert "Bugünkü Claude isteği (UTC): 43 / 100" in html and "Bu ayki harcama (" in html


def test_without_a_database_the_page_opens_and_says_so(monkeypatch):
    def broken():
        raise ConnectionError("no database")

    monkeypatch.setattr(settings, "dashboard_username", AUTH[0])
    monkeypatch.setattr(settings, "dashboard_password", AUTH[1])
    monkeypatch.setattr(main, "get_session", broken)
    page = TestClient(main.app).get("/", auth=AUTH)
    assert page.status_code == 200 and "Veritabanına ulaşılamıyor" in page.text
    assert "beklenmiyor" not in page.text  # never "nothing to do" when it does not know


@pytest.mark.parametrize("value, words", [
    (datetime(2027, 1, 1, 22, 0), "yarın 01:00"),  # the next day in Istanbul
    (datetime(2027, 1, 1, 16, 9), "bugün 19:09"), (datetime(2026, 12, 31, 12, 0), "dün 15:00"),
    (datetime(2027, 1, 4, 0, 0), "4 Ocak 03:00"), (datetime(2026, 12, 10, 0, 0), "10 Aralık 2026 03:00")])
def test_times_are_istanbul_time(value, words):
    now = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)
    assert home.local_time(value.replace(tzinfo=timezone.utc), now) == home.local_time(value, now) == words


def test_every_state_has_a_name():
    assert set(home.STATE_NAMES) == {s.value for s in VideoState}


OWN_FRAME = {"diagnosis.html", "about.html", "about_delta_ledger.html", "privacy.html", "privacy_delta_ledger.html"}


def test_every_page_shares_the_frame():
    pages = {p.name for p in TEMPLATES.glob("*.html") if not p.name.startswith("_") and p.name != "scorecard_cards.html"}
    for name in pages - OWN_FRAME:
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        assert text.startswith('{% extends "_base.html" %}') and "<nav" not in text, name
        assert re.search(r'{% set active = "[\w-]+" %}', text), name


async def test_the_menu_marks_the_page_and_loads_nothing_from_outside(env):
    for path, label in (("/", "Bugün"), ("/review", "İnceleme"), ("/videos", "Videolar"), ("/research", "Niş ve trendler")):
        html = env.page(path).text
        assert re.findall(r'aria-current="page">([^<]+)<', html) == [label]
        assert not re.search(r'(?:src|<link[^>]*href)="(?:https?:)?//', html)


def test_research_needs_the_sign_in():
    assert TestClient(main.app).get("/research").status_code == 401


async def test_video_page_opens_with_the_history_that_starts_from_no_state(env):
    """idea_gen writes the first transition with from_state=None, so every real video has one."""
    vid = await env.video("Real history", VideoState.APPROVED)
    async with env.factory() as s:
        for minutes, (before, after) in enumerate([(None, VideoState.IDEA), (VideoState.PENDING_REVIEW, VideoState.APPROVED)]):
            s.add(StateTransition(id=uuid.uuid4(), video_id=vid, from_state=before, to_state=after,
                                  created_at=NOW + timedelta(minutes=minutes)))
        await s.commit()
    page = env.page(f"/videos/{vid}")
    assert page.status_code == 200
    assert "<td>Fikir</td>" in page.text
    assert "<td>İnceleme bekliyor &rarr; Onaylandı</td>" in page.text
