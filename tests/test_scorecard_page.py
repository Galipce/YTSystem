"""Spec 0021 - the /scorecard page: window and rule read-only, the stored scorecard, the upload
(AC-1, AC-2, AC-4). Real templates behind the real operator middleware; real SQL on aiosqlite."""

import base64
from html import escape
import contextlib
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import dashboard.app.main as dashboard_main
import dashboard.app.scorecard as page
from shared import measurement as m
from shared import scorecard as sc
from shared.config import settings
from shared.models import (Channel, MeasurementWindow, PublishedVideo, ScorecardSend, StateTransition, StudioExport, StudioVideoStat,
                           Video)
from tests.studio_fixture import NAME, make_zip, row
from tests.test_scorecard import FakeClient

USER, PASSWORD = "operator", "s3cret-Passw0rd-for-tests-xyz"
GOOD = {"Authorization": "Basic " + base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()}


class Env:
    def __init__(self, factory):
        self.factory = factory

    @contextlib.asynccontextmanager
    async def session(self):
        async with self.factory() as s:
            yield s

    async def count(self, model):
        async with self.factory() as s:
            return len((await s.execute(select(model))).scalars().all())


@pytest.fixture
async def env(tmp_path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'page.db'}")
    async with engine.begin() as conn:
        for table in (Channel.__table__, Video.__table__, StateTransition.__table__, PublishedVideo.__table__,
                      StudioExport.__table__, StudioVideoStat.__table__, ScorecardSend.__table__,
                      MeasurementWindow.__table__):
            await conn.run_sync(table.create)
    e = Env(async_sessionmaker(engine, expire_on_commit=False))
    async with e.factory() as s:
        s.add(Channel(id=uuid.uuid4(), slug="mind_patterns", name="Mind Patterns", niche="n", status="active"))
        await s.commit()
    monkeypatch.setattr(page, "get_session", e.session)
    monkeypatch.setattr(settings, "dashboard_username", USER)
    monkeypatch.setattr(settings, "dashboard_password", PASSWORD)
    yield e
    await engine.dispose()


@pytest.fixture
def client(env):
    return TestClient(dashboard_main.app)


def test_window_and_rule_shown_read_only(client):
    assert client.get("/scorecard").status_code == 401  # operator only, like every other page
    html = client.get("/scorecard", headers=GOOD).text
    for text in (str(m.WINDOW_START), str(m.WINDOW_END), str(m.REPORT_DAY), *m.DECISION_RULE,
                 *(label for _, label, _ in m.THRESHOLDS), *(rule for _, _, rule in m.THRESHOLDS)):
        assert escape(text) in html
    assert "No scorecard sent yet." in html
    # no route edits the window, a threshold or the rule
    scorecard_routes = {(r.path, tuple(sorted(r.methods))) for r in dashboard_main.app.routes
                        if getattr(r, "path", "").startswith("/scorecard")}
    assert scorecard_routes == {("/scorecard", ("GET",)), ("/scorecard/upload", ("POST",))}
    assert client.post("/scorecard", headers=GOOD).status_code == 405


async def test_page_matches_scorecard(env, client):
    sent = []

    async def notify(text):
        sent.append(text)
        return True

    async def changes(since, until):
        return [{"date": "2026-12-22", "title": "fix(x): a bug"}]

    result = await sc.send_if_due(now=datetime(2026, 12, 28, 6, tzinfo=timezone.utc), notify=notify,
                                  client_factory=lambda ch: FakeClient(), changes_fetcher=changes,
                                  session_factory=env.session)
    assert result == "sent"
    html = client.get("/scorecard", headers=GOOD).text
    async with env.factory() as s:
        (send,) = (await s.execute(select(ScorecardSend))).scalars().all()
    assert f"week 2 of {m.WEEKS}" in html and "Mind Patterns" in html
    for label, value, status in sc.metric_lines(send.payload["cards"][0]):
        assert value in html and f'class="status">{status}<' in html  # same values and statuses as the message
        assert value in sent[0]
    for line in sc.ypp_lines(send.payload["cards"][0]["ypp"]):
        assert line in html
    assert "fix(x): a bug" in html and "Views of those Shorts: 0" in html


async def test_upload_stores_the_export(env, client):
    resp = client.post("/scorecard/upload", headers=GOOD, data={"channel": "mind_patterns"},
                       files={"file": ("İçerik 2026-12-01_2026-12-20 Mind Patterns.zip",
                                       make_zip([row("v1"), row("v2")]), "application/zip")},
                       follow_redirects=False)
    assert resp.status_code == 303 and "Studio%20data%20as%20of%202026-12-20" in resp.headers["location"]
    assert await env.count(StudioExport) == 1 and await env.count(StudioVideoStat) == 2
    html = client.get("/scorecard", headers=GOOD).text
    assert "latest export 2026-12-01 – 2026-12-20" in html


@pytest.mark.parametrize(
    "channel, name, data, reason",
    [
        ("mind_patterns", NAME, b"not a zip", "not a zip file"),
        ("mind_patterns", "İçerik 2026-12-01_2026-12-20 Delta Ledger.zip", make_zip([row("v1")]), "not &#39;Mind Patterns&#39;"),
        ("mind_patterns", "İçerik 2026-12-15_2026-12-20 Mind Patterns.zip", make_zip([row("v1")]), "on or before 2026-12-14"),
        ("nope", NAME, make_zip([row("v1")]), "unknown channel"),
    ],
)
async def test_refused_upload_keeps_data(env, client, channel, name, data, reason):
    client.post("/scorecard/upload", headers=GOOD, data={"channel": "mind_patterns"},
                files={"file": ("İçerik 2026-12-01_2026-12-20 Mind Patterns.zip", make_zip([row("v0")]), "application/zip")})
    resp = client.post("/scorecard/upload", headers=GOOD, data={"channel": channel},
                       files={"file": (name, data, "application/zip")})
    assert resp.status_code == 400
    assert "Upload refused" in resp.text and reason in resp.text and 'role="alert"' in resp.text
    assert await env.count(StudioExport) == 1 and await env.count(StudioVideoStat) == 1  # unchanged


async def test_undelivered_scorecard_is_on_the_page(env, client):
    # Review r1, H-1: the page shows the scorecard even when Telegram refused it.
    async def refuses(text):
        return False

    async def changes(since, until):
        return []

    result = await sc.send_if_due(now=datetime(2026, 12, 28, 6, tzinfo=timezone.utc), notify=refuses,
                                  client_factory=lambda ch: FakeClient(), changes_fetcher=changes,
                                  session_factory=env.session)
    assert result == "failed"
    html = client.get("/scorecard", headers=GOOD).text
    assert "week 2 of 8" in html and "Not delivered to Telegram yet" in html


async def test_undelivered_final_is_provisional(env, client, monkeypatch):
    # Review r2, Low-2 / Info-1: an undelivered week-8 report reads provisional, the pending card stays.
    async with env.factory() as s:
        s.add(ScorecardSend(id=uuid.uuid4(), week=8, kind="final", delivered=False, text="t",
                            payload={"kind": "final", "week": 8, "sent_on": "2027-02-08", "analytics_as_of": "2027-02-06",
                                     "cards": [], "changes": [], "decision": "continue"}))
        await s.commit()
    monkeypatch.setattr(sc, "today_local", lambda now=None: m.REPORT_DAY + timedelta(days=1))
    html = client.get("/scorecard", headers=GOOD).text
    assert "Decision: CONTINUE (provisional" in html and "Week-8 decision not recorded yet" in html
    async with env.factory() as s:
        (await s.execute(select(ScorecardSend))).scalars().one().delivered = True
        await s.commit()
    html = client.get("/scorecard", headers=GOOD).text
    assert "Decision: CONTINUE</p>" in html and "not recorded yet" not in html


async def test_the_page_shows_the_restarted_window(env, client):
    # Spec 0024 (AC-1): the page reads the restarted window and states the restart and its reason.
    async with env.factory() as s:
        s.add(MeasurementWindow(id=uuid.uuid4(), start=m.restart_start(datetime(2026, 12, 16).date()),
                                reason=m.RESTART_REASON, recorded_on=datetime(2026, 12, 16).date()))
        s.add(ScorecardSend(id=uuid.uuid4(), window_start=m.WINDOW_START, week=1, kind="weekly", delivered=True,
                            text="old", payload={"kind": "weekly", "week": 1, "sent_on": "2026-12-21",
                                                 "analytics_as_of": "2026-12-19", "cards": [], "changes": []}))
        await s.commit()
    html = client.get("/scorecard", headers=GOOD).text
    assert "2026-12-21 to 2027-02-14" in html and "week-8 decision report on 2027-02-15" in html
    assert "Window restarted" in html and escape(m.RESTART_REASON) in html
    assert "No scorecard sent yet." in html  # the old window's week 1 is not this window's scorecard


async def test_the_page_shows_the_30_second_retention_lines(env, client):
    # Spec 0024 (AC-9): page and message carry the same retention lines.
    sent = []

    async def notify(text):
        sent.append(text)
        return True

    async def changes(since, until):
        return []

    async with env.factory() as s:
        ch = (await s.execute(select(Channel))).scalars().one()
        s.add(Video(id=uuid.uuid4(), channel="c", channel_id=ch.id, niche="n", title="A video",
                    youtube_video_id="A", scheduled_publish_at=datetime(2026, 12, 15, 16, tzinfo=timezone.utc)))
        await s.commit()
    fake = FakeClient()
    fake.curves = {"A": [(0.05, 0.42), (0.06, 0.4)]}
    assert await sc.send_if_due(now=datetime(2026, 12, 28, 6, tzinfo=timezone.utc), notify=notify,
                                client_factory=lambda ch: fake, changes_fetcher=changes,
                                session_factory=env.session) == "sent"
    html = client.get("/scorecard", headers=GOOD).text
    for line in ("Still watching at 30 s - A video: 42.0%", "Still watching at 30 s - channel median: 42.0%"):
        assert line in html and line in sent[0]
