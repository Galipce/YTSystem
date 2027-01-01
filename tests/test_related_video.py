"""Spec 0015 — the "Related video" reminder (scheduler) and the dashboard list and mark.

Real SQL against aiosqlite; Telegram is faked. The page is the real template behind the real
operator middleware (spec 0001)."""

import base64
import contextlib
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import dashboard.app.main as dashboard_main
from scheduler import main as scheduler
from shared.config import settings
from shared.models import Channel, StateTransition, Video, VideoState

NOW = datetime.now(timezone.utc).replace(microsecond=0)  # the page reads the real clock
USER, PASSWORD = "operator", "s3cret-Passw0rd-for-tests-xyz"
GOOD = {"Authorization": "Basic " + base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()}


class Harness:
    def __init__(self, factory):
        self.factory = factory
        self.sent = []
        self.telegram_up = True

    @contextlib.asynccontextmanager
    async def session(self):
        async with self.factory() as s:
            yield s

    async def short(self, *, related="pending", public_at=NOW - timedelta(hours=1), title="Sunk Cost Fallacy"):
        async with self.factory() as s:
            if not hasattr(self, "channel_id"):
                ch = Channel(id=uuid.uuid4(), slug="mind_patterns", name="Mind Patterns", niche="p", status="paused")
                s.add(ch)
                self.channel_id = ch.id
            v = Video(id=uuid.uuid4(), channel="c", channel_id=self.channel_id, niche="n", state=VideoState.UPLOADED,
                      title=title, youtube_video_id="LONG1", shorts_youtube_video_id="SHORT1",
                      scheduled_publish_at=public_at - timedelta(days=1), shorts_scheduled_publish_at=public_at,
                      related_video=related, created_at=NOW - timedelta(days=3), updated_at=NOW - timedelta(days=3))
            s.add(v)
            await s.commit()
            return v.id

    async def get(self, video_id):
        async with self.factory() as s:
            return await s.get(Video, video_id)


@pytest.fixture
async def env(tmp_path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'related.db'}")
    async with engine.begin() as conn:
        for table in (Channel.__table__, Video.__table__, StateTransition.__table__):
            await conn.run_sync(table.create)
    h = Harness(async_sessionmaker(engine, expire_on_commit=False))

    async def telegram(text):
        if not h.telegram_up:
            return False
        h.sent.append(text)
        return True

    monkeypatch.setattr(scheduler, "get_session", h.session)
    monkeypatch.setattr(scheduler, "notify_telegram", telegram)
    monkeypatch.setattr(dashboard_main, "get_session", h.session)
    monkeypatch.setattr(settings, "dashboard_username", USER)
    monkeypatch.setattr(settings, "dashboard_password", PASSWORD)
    yield h
    await engine.dispose()


async def remind(now=NOW):
    return await scheduler.remind_related_videos({}, now=now)


# --- AC-7: the reminder -----------------------------------------------------------------------


async def test_one_reminder_after_the_short_is_public(env):
    video_id = await env.short(public_at=NOW + timedelta(hours=2))
    assert await remind() == 0 and env.sent == []  # not public yet
    assert await remind(NOW + timedelta(hours=3)) == 1
    [text] = env.sent
    assert "https://studio.youtube.com/video/SHORT1/edit" in text and "https://youtube.com/watch?v=LONG1" in text
    assert "Sunk Cost Fallacy" in text and "Related video" in text
    assert await remind(NOW + timedelta(hours=4)) == 0 and len(env.sent) == 1  # one message per video
    assert (await env.get(video_id)).related_video == "reminded"


async def test_failed_send_is_retried(env, caplog):
    video_id = await env.short()
    env.telegram_up = False
    assert await remind() == 0
    assert (await env.get(video_id)).related_video == "pending"
    assert "not sent - retried next hour" in caplog.text
    env.telegram_up = True
    assert await remind(NOW + timedelta(hours=1)) == 1 and len(env.sent) == 1


async def test_a_mark_during_the_send_is_kept(env, monkeypatch):
    """Review r1, I-3: the owner presses "Related video set" while the reminder is being sent."""
    video_id = await env.short()

    async def telegram_while_owner_marks(text):
        async with env.factory() as s:
            (await s.get(Video, video_id)).related_video = "set"
            await s.commit()
        env.sent.append(text)
        return True

    monkeypatch.setattr(scheduler, "notify_telegram", telegram_while_owner_marks)
    assert await remind() == 1
    assert (await env.get(video_id)).related_video == "set"


async def test_marked_video_gets_no_reminder(env):
    await env.short(related="set")
    assert await remind() == 0 and env.sent == []


def test_reminder_runs_every_hour():
    [job] = [j for j in scheduler.WorkerSettings.cron_jobs if j.coroutine is scheduler.remind_related_videos]
    assert job.minute == {20} and job.hour is None


# --- AC-8: the dashboard list and mark ------------------------------------------------------------


def page(env):
    return TestClient(dashboard_main.app).get("/related-videos", headers=GOOD)


async def test_list_empty_state(env):
    await env.short(public_at=NOW + timedelta(days=5))  # not public yet: not listed
    response = page(env)
    assert response.status_code == 200
    assert "İlgili videosu ayarlanacak Short yok." in response.text
    assert "İlgili videoyu ayarladım</button>" not in response.text


async def test_list_row_has_both_links_and_button(env):
    pending = await env.short(title="Sunk Cost Fallacy")
    reminded = await env.short(related="reminded", title="Anchoring Bias")
    await env.short(related="set", title="Loss Aversion")
    html = page(env).text
    assert "Sunk Cost Fallacy" in html and "Anchoring Bias" in html and "Loss Aversion" not in html
    assert 'href="https://studio.youtube.com/video/SHORT1/edit"' in html and ">Short'u Studio'da aç</a>" in html
    assert 'href="https://youtube.com/watch?v=LONG1"' in html and ">Uzun videosu</a>" in html
    for video_id in (pending, reminded):
        assert f'action="/related-videos/{video_id}/set"' in html
    assert html.count('<button class="btn primary" type="submit">İlgili videoyu ayarladım</button>') == 2
    assert "ayarlanacak Short yok" not in html


async def test_mark_removes_the_row(env):
    video_id = await env.short()
    client = TestClient(dashboard_main.app)
    response = client.post(f"/related-videos/{video_id}/set", headers=GOOD, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/related-videos"
    assert (await env.get(video_id)).related_video == "set"
    assert "İlgili videosu ayarlanacak Short yok." in page(env).text
    assert await remind() == 0 and env.sent == []  # no reminder follows


async def test_page_needs_sign_in(env):
    video_id = await env.short()
    client = TestClient(dashboard_main.app)
    for response in (client.get("/related-videos"),
                     client.post(f"/related-videos/{video_id}/set", follow_redirects=False)):
        assert response.status_code == 401  # the dashboard's sign-in challenge, like every page (spec 0001)
        assert response.headers["www-authenticate"].lower().startswith("basic")
    assert (await env.get(video_id)).related_video == "pending"


async def test_long_form_not_public_or_missing_is_never_reminded_or_listed(env):
    """Review r1, L-1: a channel without a calendar may put a Short out before its long-form."""
    early = await env.short(title="Long-form Later")
    missing = await env.short(title="No Long-form")
    async with env.factory() as s:
        (await s.get(Video, early)).scheduled_publish_at = NOW + timedelta(days=2)
        (await s.get(Video, missing)).youtube_video_id = None
        await s.commit()
    assert await remind() == 0 and env.sent == []
    html = page(env).text
    assert "Long-form Later" not in html and "No Long-form" not in html and "watch?v=None" not in html


# --- AC-10: Shorts from before deploy -------------------------------------------------------------


async def test_pre_deploy_short_never_listed_or_reminded(env):
    await env.short(related=None, title="Old Short")
    assert await remind() == 0 and env.sent == []
    assert "Old Short" not in page(env).text
