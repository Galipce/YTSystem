"""Spec 0021 - the weekly scorecard and the week-8 report (AC-2, AC-3, AC-4, AC-6, AC-7, AC-8).

Real SQL against aiosqlite; YouTube, GitHub and Telegram are fakes that record every call."""

import contextlib
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from shared import measurement as m
from shared import scorecard as sc
from shared.models import (Channel, MeasurementWindow, PublishedVideo, ScorecardSend, StateTransition, StudioExport, StudioVideoStat,
                           Video, VideoState)
from shared.studio_export import StudioExportError, parse
from shared.youtube_client import YouTubeClient
from tests.studio_fixture import make_zip, row

WEEK2 = datetime(2026, 12, 28, 6, 0, tzinfo=timezone.utc)  # Monday 09:00 Istanbul: weeks 1-2 completed
REPORT = datetime(2027, 2, 8, 6, 0, tzinfo=timezone.utc)  # the week-8 report


def at(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, 16, 0, tzinfo=timezone.utc)  # 19:00 Istanbul


class FakeClient:
    def __init__(self, privacy=None, traffic=None, fail=False):
        self.privacy = privacy or {}
        self.traffic = traffic if traffic is not None else {"SUBSCRIBER": 30, "RELATED_VIDEO": 20, "YT_SEARCH": 50}
        self.fail = fail
        self.traffic_ids = None

    async def get_video_privacy(self, ids):
        if self.fail:
            raise RuntimeError("quota")
        return {i: self.privacy.get(i, "public") for i in ids if self.privacy.get(i) != "deleted"}

    async def get_traffic_source_views(self, ids, start, end):
        self.traffic_ids = list(ids)
        return self.traffic

    async def get_videos_views(self, ids, start, end):
        self.views_ids = list(ids)
        return 777

    async def get_content_type_totals(self, start, end):
        return {"shorts": {"views": 5000, "estimatedMinutesWatched": 100},
                "videoOnDemand": {"views": 900, "estimatedMinutesWatched": 600}}

    async def channel_report_rows(self, metrics, start, end, dimensions=None, filters=None):
        return [{"subscribersGained": 17}]

    async def get_my_subscriber_count(self):
        return 234

    # spec 0024: the 30-second retention line
    durations = None
    curves = None

    async def get_video_durations(self, ids):
        return {i: (self.durations or {}).get(i, 584) for i in ids}

    async def get_retention_curve(self, video_id, start, end):
        curve = (self.curves or {}).get(video_id)
        if isinstance(curve, Exception):
            raise curve
        return curve or []


class Env:
    def __init__(self, factory):
        self.factory = factory
        self.sent = []
        self.telegram_up = True
        self.client = FakeClient()
        self.changes = [{"date": "2026-12-22", "title": "fix(x): a bug"}]
        self.change_calls = []

    @contextlib.asynccontextmanager
    async def session(self):
        async with self.factory() as s:
            yield s

    async def notify(self, text):
        self.sent.append(text)
        return self.telegram_up

    async def fetch_changes(self, since, until):
        self.change_calls.append((since, until))
        return self.changes

    async def channel(self, slug="mind_patterns", name="Mind Patterns"):
        async with self.factory() as s:
            ch = Channel(id=uuid.uuid4(), slug=slug, name=name, niche="n", status="active")
            s.add(ch)
            await s.commit()
            return ch

    async def long(self, ch, yid, day, shorts_id=None, short_day=None):
        async with self.factory() as s:
            s.add(Video(id=uuid.uuid4(), channel="c", channel_id=ch.id, niche="n", state=VideoState.UPLOADED,
                        title=f"title {yid}", youtube_video_id=yid, scheduled_publish_at=at(day),
                        shorts_youtube_video_id=shorts_id,
                        shorts_scheduled_publish_at=at(short_day or day) if shorts_id else None))
            await s.commit()

    async def export(self, ch, rows, range_end=date(2027, 2, 7), range_start=date(2026, 12, 1)):
        name = f"İçerik {range_start}_{range_end} {ch.name}.zip"
        parsed = parse(name, make_zip(rows))
        async with self.factory() as s:
            await sc.store_export(s, ch, name, parsed)

    async def run(self, now):
        return await sc.send_if_due(now=now, notify=self.notify, client_factory=lambda ch: self.client,
                                    changes_fetcher=self.fetch_changes, session_factory=self.session)

    async def sends(self):
        async with self.factory() as s:
            return (await s.execute(select(ScorecardSend))).scalars().all()


@pytest.fixture
async def env(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'scorecard.db'}")
    async with engine.begin() as conn:
        for table in (Channel.__table__, Video.__table__, StateTransition.__table__, PublishedVideo.__table__,
                      StudioExport.__table__, StudioVideoStat.__table__, ScorecardSend.__table__,
                      MeasurementWindow.__table__):
            await conn.run_sync(table.create)
    yield Env(async_sessionmaker(engine, expire_on_commit=False))
    await engine.dispose()


def _published(day: date) -> str:
    return day.strftime("%b %d, %Y").replace(" 0", " ")


async def test_only_judged_long_form_enter_decision(env):
    ch = await env.channel()
    rows = []
    judged = [m.WINDOW_START + timedelta(days=3 * i) for i in range(12)]  # all inside weeks 1-6
    for i, day in enumerate(judged):
        await env.long(ch, f"L{i}", day, shorts_id=f"S{i}")
        rows += [row(f"L{i}", published=_published(day), impressions=400 + i, ctr=4.0, viewed=35.0),
                 row(f"S{i}", published=_published(day), duration=40, impressions=9000, ctr=20.0, viewed=90.0)]
    week7 = m.WINDOW_START + timedelta(weeks=6, days=1)
    await env.long(ch, "W7", week7)
    before = m.WINDOW_START - timedelta(days=2)
    await env.long(ch, "OLD", before)
    for day, yid in ((m.WINDOW_START + timedelta(days=1), "PRIV"), (m.WINDOW_START + timedelta(days=2), "GONE"),
                     (m.WINDOW_START + timedelta(days=4), "UNL")):
        await env.long(ch, yid, day)
        rows.append(row(yid, published=_published(day), impressions=1, ctr=0.1, viewed=1.0))
    rows += [row("W7", published=_published(week7), impressions=1), row("OLD", published=_published(before), impressions=1)]
    rows.append(row("EXT", published=_published(m.WINDOW_START + timedelta(days=5)), duration=30, impressions=1))
    await env.export(ch, rows)
    env.client = FakeClient(privacy={"PRIV": "private", "GONE": "deleted", "UNL": "unlisted"})

    assert await env.run(REPORT) == "sent"
    (send,) = await env.sends()
    card = send.payload["cards"][0]
    assert send.kind == "final" and send.week == 8
    assert sorted(card["kept_ids"]) == sorted(f"L{i}" for i in range(12))  # no Short, W7, OLD, removed, EXT
    assert card["counted"] == 12
    assert card["metrics"]["impressions"] == 405.5 and card["metrics"]["ctr"] == 4.0
    assert {(x["id"], x["reason"]) for x in card["left_out"]} == {("PRIV", "private"), ("GONE", "deleted"),
                                                                   ("UNL", "unlisted")}
    assert sorted(env.client.traffic_ids) == sorted([f"L{i}" for i in range(12)])
    assert card["decision"] == m.CONTINUE and send.payload["decision"] == m.CONTINUE
    assert "Studio data as of 2027-02-07" in send.text and "DECISION: CONTINUE" in send.text
    assert "Left out: title PRIV - private" in send.text


async def test_weekly_text_has_every_line(env):
    mp = await env.channel()
    dl = await env.channel("delta_ledger", "Delta Ledger")
    await env.long(mp, "L1", date(2026, 12, 15), shorts_id="S1", short_day=date(2026, 12, 16))
    await env.long(mp, "L0", date(2026, 12, 10), shorts_id="S0")  # before the window: neither counted
    await env.export(mp, [row("L1", published="Dec 15, 2026")], range_end=date(2026, 12, 26))
    assert await env.run(WEEK2) == "sent"
    (text,) = env.sent
    assert text.startswith("📊 YTSystem scorecard - week 2 of 8")
    assert "■ Mind Patterns" in text and "■ Delta Ledger" in text
    assert text.index("■ Mind Patterns") < text.index("■ Delta Ledger")
    for _, label, _ in m.THRESHOLDS:
        assert text.count(label) == 2
    for line in ("Studio data as of 2026-12-26", "YouTube Analytics as of 2026-12-26", "Long-form published: 1",
                 "Shorts published: 1 · Views of those Shorts: 777", "Subscribers gained in the window: 17",
                 "Partner Programme:", "→ met", "→ not enough data"):
        assert line in text
    assert "DECISION" not in text
    assert env.client.views_ids == ["S1"]  # only the Shorts published in the window (review r1, M-3)
    (send,) = await env.sends()
    assert send.payload["cards"][0]["metrics"]["impressions"] == 400.0 and send.text == text


async def test_no_studio_data_lines(env):
    ch = await env.channel()
    await env.long(ch, "L1", date(2026, 12, 15))
    assert await env.run(WEEK2) == "sent"
    card = (await env.sends())[0].payload["cards"][0]
    assert card["studio_ok"] is False and card["metrics"]["impressions"] is None
    lines = sc.metric_lines(card)
    assert [v for _, v, _ in lines[:3]] == [sc.NO_STUDIO] * 3
    assert "Studio data: no Studio data this week" in env.sent[0]

    # an export older than a week is "no Studio data this week" too - never its stale numbers
    ch2 = await env.channel("delta_ledger", "Delta Ledger")
    await env.export(ch2, [row("X1", published="Dec 15, 2026")], range_end=date(2026, 12, 19))
    async with env.factory() as s:
        card2 = await sc.gather_card(s, ch2, date(2026, 12, 28), False, FakeClient())
    assert card2["studio_ok"] is False and card2["metrics"]["impressions"] is None


async def test_refused_store_keeps_data(env):
    ch = await env.channel()
    good = parse("İçerik 2026-12-01_2026-12-20 Mind Patterns.zip", make_zip([row("v1")]))
    wrong_channel = parse("İçerik 2026-12-01_2026-12-20 Delta Ledger.zip", make_zip([row("v1")]))
    too_late = parse("İçerik 2026-12-15_2026-12-20 Mind Patterns.zip", make_zip([row("v1")]))
    async with env.factory() as s:
        await sc.store_export(s, ch, "a.zip", good)
    for bad, reason in ((wrong_channel, "not 'Mind Patterns'"), (too_late, "on or before 2026-12-14")):
        async with env.factory() as s:
            with pytest.raises(StudioExportError, match=reason):
                await sc.store_export(s, ch, "b.zip", bad)
    async with env.factory() as s:
        assert len((await s.execute(select(StudioExport))).scalars().all()) == 1
        assert len((await s.execute(select(StudioVideoStat))).scalars().all()) == 1


async def test_changes_listed(env):
    await env.channel()
    assert await env.run(WEEK2) == "sent"
    assert env.change_calls[-1] == (m.WINDOW_START, date(2026, 12, 28))
    assert "Changes merged to master (check none touched the format):\n- 2026-12-22 fix(x): a bug" in env.sent[-1]

    env.changes = None
    assert await env.run(datetime(2027, 1, 4, 6, 0, tzinfo=timezone.utc)) == "sent"  # week 3
    assert env.change_calls[-1] == (m.WINDOW_START + timedelta(weeks=2), date(2027, 1, 4))  # since the last one
    assert "Changes merged to master: change list unavailable" in env.sent[-1]

    env.changes = []
    assert await env.run(REPORT) == "sent"
    assert env.change_calls[-1] == (m.WINDOW_START, m.REPORT_DAY)  # the report lists the whole window
    assert "Changes merged to master: none" in env.sent[-1]


async def test_fetch_changes_reads_github(monkeypatch):
    calls = []
    pages = {
        None: ([{"commit": {"message": "feat(0021): b\n\nbody", "committer": {"date": "2026-12-23T10:00:00Z"}}}],
               "https://api.github.com/next2"),
        "https://api.github.com/next2": ([{"commit": {"message": "fix: a", "committer": {"date": "2026-12-22T10:00:00Z"}}}],
                                         None),
    }

    class FakeResponse:
        def __init__(self, items, next_url):
            self.items = items
            self.links = {"next": {"url": next_url}} if next_url else {}

        def raise_for_status(self):
            pass

        def json(self):
            return self.items

    class FakeHttp:
        def __init__(self, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url, params=None, headers=None):
            calls.append((url, params))
            return FakeResponse(*pages[None if params else url])

    monkeypatch.setattr(sc.httpx, "AsyncClient", FakeHttp)
    changes = await sc.fetch_changes(date(2026, 12, 14), date(2026, 12, 28))
    # both pages, oldest first (review r1, M-2: no page is dropped)
    assert changes == [{"date": "2026-12-22", "title": "fix: a"}, {"date": "2026-12-23", "title": "feat(0021): b"}]
    url, params = calls[0]
    assert url.endswith("/repos/Galipce/YTSystem/commits") and params["sha"] == "master"
    assert params["since"] == "2026-12-13T21:00:00+00:00"  # 00:00 Istanbul
    assert calls[1] == ("https://api.github.com/next2", None) and len(calls) == 2

    class Endless(FakeHttp):
        async def get(self, url, params=None, headers=None):
            calls.append((url, params))
            return FakeResponse([{"commit": {"message": "x", "committer": {"date": "2026-12-20T00:00:00Z"}}}],
                                "https://api.github.com/more")

    calls.clear()
    monkeypatch.setattr(sc.httpx, "AsyncClient", Endless)
    changes = await sc.fetch_changes(date(2026, 12, 14), date(2026, 12, 28))
    assert len(calls) == sc.CHANGES_MAX_PAGES and changes[0]["title"].startswith("(list truncated")

    class Down(FakeHttp):
        async def get(self, *a, **k):
            raise RuntimeError("offline")

    monkeypatch.setattr(sc.httpx, "AsyncClient", Down)
    assert await sc.fetch_changes(date(2026, 12, 14), date(2026, 12, 28)) is None


async def test_partner_programme_lines(env):
    await env.channel()
    assert await env.run(WEEK2) == "sent"
    card = (await env.sends())[0].payload["cards"][0]
    assert card["ypp"] == {"subscribers": 234, "watch_hours": 10.0, "shorts_views_90d": 5000}
    text = env.sent[0]
    assert "Subscribers: 234 / 1,000" in text
    assert "Long-form watch hours, last 365 days (YouTube Analytics): 10.0 / 8,000" in text
    assert "Shorts views, last 90 days: 5,000 / 20,000,000" in text
    assert sc.ypp_lines({"subscribers": None})[0] == "Subscribers: unavailable / 1,000"


async def test_failed_run_alerts_once_and_retries(env):
    await env.channel()

    def broken(ch):
        raise RuntimeError("token revoked")

    result = await sc.send_if_due(now=WEEK2, notify=env.notify, client_factory=broken,
                                  changes_fetcher=env.fetch_changes, session_factory=env.session)
    assert result == "failed"
    assert len(env.sent) == 1 and env.sent[0].startswith("⚠️ YTSystem scorecard (week 2) failed")
    assert await env.sends() == []

    env.telegram_up = False  # Telegram down: stored for the page, not delivered, so the next run sends it
    assert await env.run(WEEK2 + timedelta(days=1)) == "failed"
    (row,) = await env.sends()
    assert row.delivered is False and row.week == 2
    assert env.sent[-1].startswith("⚠️ YTSystem scorecard (week 2) did not reach Telegram")

    env.telegram_up = True
    assert await env.run(WEEK2 + timedelta(days=1)) == "sent"  # Tuesday: the retry
    assert await env.run(WEEK2 + timedelta(days=2)) is None  # once per week
    assert [(s.week, s.delivered) for s in await env.sends()] == [(2, True)]  # one row, now delivered
    assert await env.run(datetime(2026, 12, 14, 6, tzinfo=timezone.utc)) is None  # nothing completed yet


async def test_scheduler_job_is_daily_and_never_raises(monkeypatch):
    from scheduler import main as scheduler

    calls = []

    async def fake_send_if_due():
        calls.append(1)
        raise RuntimeError("boom")

    monkeypatch.setattr(scheduler, "send_scorecard_if_due", fake_send_if_due)
    await scheduler.send_scorecard(None)  # swallowed: production crons are unaffected
    assert calls == [1]
    job = next(j for j in scheduler.WorkerSettings.cron_jobs if j.name == "cron:send_scorecard")
    assert job.hour == {6} and job.minute == {0} and job.weekday is None


async def test_youtube_report_calls_are_read_only():
    client = object.__new__(YouTubeClient)
    analytics, data = [], []

    async def fake_analytics(params):
        analytics.append(params)
        if params.get("dimensions") == "insightTrafficSourceType":
            return {"columnHeaders": [{"name": "insightTrafficSourceType"}, {"name": "views"}],
                    "rows": [["SUBSCRIBER", 5], ["RELATED_VIDEO", 3]]}
        return {"columnHeaders": [{"name": "creatorContentType"}, {"name": "views"}], "rows": [["shorts", 7]]}

    async def fake_get(path, params, cost):
        data.append((path, params))
        if params.get("part") == "statistics":
            return {"items": [{"statistics": {"subscriberCount": "42"}}]}
        return {"items": [{"id": "a", "status": {"privacyStatus": "public"}}]}

    client._analytics_get = fake_analytics
    client._get = fake_get
    ids = [f"v{i}" for i in range(501)]
    assert await client.get_traffic_source_views(ids, "2026-12-14", "2026-12-26") == {"SUBSCRIBER": 10, "RELATED_VIDEO": 6}
    assert len(analytics) == 2 and analytics[0]["filters"].count(",") == 499 and analytics[0]["ids"] == "channel==MINE"
    assert await client.get_videos_views(ids, "a", "b") == 14  # two batches of 7
    assert "dimensions" not in analytics[-1] and analytics[-1]["filters"].startswith("video==v500")
    assert (await client.get_content_type_totals("a", "b"))["shorts"]["views"] == 7
    assert analytics[-1]["metrics"] == "views,estimatedMinutesWatched"
    assert await client.get_my_subscriber_count() == 42
    assert await client.get_video_privacy(["a", "b"]) == {"a": "public"}
    assert all(path in ("channels", "videos") for path, _ in data)
    assert sc.share({"SUBSCRIBER": 10, "RELATED_VIDEO": 5, "YT_SEARCH": 85}) == 15.0
    assert sc.share({}) is None and sc.share({"YT_SEARCH": 0}) is None


async def _judged_channel(env, impressions=400):
    """Mind Patterns with 12 judged long-form videos and a fresh export (review r1, H-2)."""
    ch = await env.channel()
    rows = []
    for i in range(12):
        day = m.WINDOW_START + timedelta(days=3 * i)
        await env.long(ch, f"L{i}", day)
        rows.append(row(f"L{i}", published=_published(day), impressions=impressions))
    return ch, rows


async def test_week8_decision_waits_for_a_fresh_export(env):
    ch, rows = await _judged_channel(env)
    await env.export(ch, rows, range_end=date(2027, 1, 20))  # older than a week on 2027-02-08
    assert await env.run(REPORT) == "pending"
    assert await env.sends() == []
    assert env.sent[-1].startswith("⏳ YTSystem week-8 decision pending - missing: this week's Studio export")
    await env.export(ch, rows, range_end=date(2027, 2, 7))
    assert await env.run(REPORT + timedelta(days=1)) == "sent"  # the next daily run decides
    (send,) = await env.sends()
    assert send.kind == "final" and send.payload["decision"] == m.CONTINUE


async def test_week8_decision_waits_for_the_removed_video_check(env):
    ch, rows = await _judged_channel(env)
    await env.export(ch, rows)
    env.client = FakeClient(fail=True)  # Data API down: removed videos could slip in (review r1, M-1)
    assert await env.run(REPORT) == "pending"
    assert "the removed-video check" in env.sent[-1] and await env.sends() == []


async def test_week8_decision_waits_for_traffic_unless_impressions_settle_it(env):
    ch, rows = await _judged_channel(env)
    await env.export(ch, rows)
    env.client = FakeClient(traffic={})
    assert await env.run(REPORT) == "pending"
    assert "traffic sources" in env.sent[-1] and await env.sends() == []


async def test_low_impressions_decide_without_traffic(env):
    ch, rows = await _judged_channel(env, impressions=120)
    await env.export(ch, rows)
    env.client = FakeClient(traffic={})
    assert await env.run(REPORT) == "sent"
    assert (await env.sends())[0].payload["decision"] == m.CHANGE


async def test_weekly_card_names_a_failed_removed_video_check(env):
    ch = await env.channel()
    await env.long(ch, "L1", date(2026, 12, 15))
    env.client = FakeClient(fail=True)
    assert await env.run(WEEK2) == "sent"
    assert "Not available this run: the removed-video check (YouTube Data API)" in env.sent[-1]


async def test_long_scorecard_is_split_under_the_telegram_limit(env):
    # Review r1, H-1: Telegram refuses a message over 4096 characters.
    ch = await env.channel()
    await env.long(ch, "L1", date(2026, 12, 15))
    env.changes = [{"date": "2026-12-22", "title": f"fix(0021): change number {i} " + "x" * 100} for i in range(100)]
    delivered = []

    async def telegram(text):
        delivered.append(text)
        return len(text) <= 4096  # what Telegram does

    result = await sc.send_if_due(now=WEEK2, notify=telegram, client_factory=lambda c: env.client,
                                  changes_fetcher=env.fetch_changes, session_factory=env.session)
    assert result == "sent" and len(delivered) > 1
    assert all(len(part) <= 4096 for part in delivered)
    assert "\n".join(delivered) == (await env.sends())[0].text  # nothing lost between the parts
    assert sc.split_message("a" * 9000, limit=4000) == ["a" * 4000, "a" * 4000, "a" * 1000]
    assert sc.split_message("") == [""]


async def test_week8_message_counts_changes_and_the_page_lists_them(env):
    ch = await env.channel()
    env.changes = [{"date": "2026-12-22", "title": f"change {i}"} for i in range(300)]
    assert await env.run(REPORT) == "sent"
    (send,) = await env.sends()
    assert "Changes merged to master during the window: 300 - full list on /scorecard" in send.text
    assert "change 299" not in send.text and len(send.payload["changes"]) == 300
    assert len(send.text) <= 4096


async def test_refused_send_is_on_the_page_and_alerts(env):
    ch = await env.channel()

    async def refuses_long(text):
        env.sent.append(text)
        return not text.startswith("📊")  # Telegram refuses the scorecard itself, takes the short alert

    result = await sc.send_if_due(now=WEEK2, notify=refuses_long, client_factory=lambda c: env.client,
                                  changes_fetcher=env.fetch_changes, session_factory=env.session)
    assert result == "failed"
    assert env.sent[-1].startswith("⚠️ YTSystem scorecard (week 2) did not reach Telegram - it is on /scorecard")
    (row,) = await env.sends()
    assert row.delivered is False and row.payload["week"] == 2


async def test_weekly_medians_take_only_window_long_form(env):
    # Review r1, L-4: AC-3's first clause on the weekly path, with the same kinds of video mixed in.
    ch = await env.channel()
    await env.long(ch, "L1", date(2026, 12, 15), shorts_id="S1")
    await env.long(ch, "L2", date(2026, 12, 22))
    await env.long(ch, "OLD", date(2026, 12, 10))
    await env.long(ch, "PRIV", date(2026, 12, 16))
    await env.long(ch, "LATE", date(2027, 1, 4))  # published on the scorecard day: not yet in
    await env.export(ch, [
        row("L1", published="Dec 15, 2026", impressions=100), row("L2", published="Dec 22, 2026", impressions=300),
        row("S1", published="Dec 15, 2026", duration=40, impressions=9000),
        row("OLD", published="Dec 10, 2026", impressions=9000), row("PRIV", published="Dec 16, 2026", impressions=9000),
        row("EXT", published="Dec 17, 2026", duration=30, impressions=9000),  # unknown to the DB, Short by length
    ], range_end=date(2027, 1, 2))
    env.client = FakeClient(privacy={"PRIV": "private"})
    assert await env.run(datetime(2027, 1, 4, 6, tzinfo=timezone.utc)) == "sent"  # week 3
    card = (await env.sends())[0].payload["cards"][0]
    assert sorted(card["kept_ids"]) == ["L1", "L2"]
    assert sorted(env.client.traffic_ids) == ["L1", "L2"]
    assert card["metrics"]["impressions"] == 200.0  # median of 100 and 300 only
    assert card["left_out"] == [{"id": "PRIV", "title": "title PRIV", "reason": "private"}]
    assert (card["long_published"], card["shorts_published"]) == (3, 2)  # L1 L2 PRIV · S1 EXT (not OLD, not LATE)


async def test_a_known_miss_decides_without_traffic(env):
    # Review r2, Low-1: impressions >= 300 but click-through missed is "change", traffic or not.
    ch = await env.channel()
    rows = []
    for i in range(12):
        day = m.WINDOW_START + timedelta(days=3 * i)
        await env.long(ch, f"L{i}", day)
        rows.append(row(f"L{i}", published=_published(day), impressions=400, ctr=2.0))
    await env.export(ch, rows)
    env.client = FakeClient(traffic={})
    assert await env.run(REPORT) == "sent"
    assert (await env.sends())[0].payload["decision"] == m.CHANGE


async def test_delivered_but_not_marked_raises_no_false_alarm(env):
    # Review r2, Low-3 (round-1 L-1): the send worked, only the "delivered" commit failed.
    await env.channel()
    commits = {"n": 0}

    @contextlib.asynccontextmanager
    async def flaky_session():
        async with env.factory() as s:
            real_commit = s.commit

            async def commit():
                commits["n"] += 1
                if commits["n"] == 2:  # 1 = the row before the send, 2 = the delivered mark
                    raise RuntimeError("db hiccup")
                await real_commit()

            s.commit = commit
            yield s

    result = await sc.send_if_due(now=WEEK2, notify=env.notify, client_factory=lambda c: env.client,
                                  changes_fetcher=env.fetch_changes, session_factory=flaky_session)
    assert result == "sent"
    assert not any(t.startswith("⚠️") for t in env.sent)
    (row_,) = await env.sends()
    assert row_.delivered is False  # sent again tomorrow: the accepted cost


# --- Spec 0024 (Requirement 1, AC-1): the restarted window -------------------------------------

RESTART = m.Window(start=date(2026, 12, 21), restarted_from=m.WINDOW_START, reason=m.RESTART_REASON,
                   recorded_on=date(2026, 12, 16))


async def _restart(env, deploy_day=date(2026, 12, 16)):
    async with env.factory() as s:
        s.add(MeasurementWindow(id=uuid.uuid4(), start=m.restart_start(deploy_day), reason=m.RESTART_REASON,
                                recorded_on=deploy_day))
        await s.commit()


async def test_the_restarted_window_judges_only_videos_after_the_restart(env):
    ch = await env.channel()
    await env.long(ch, "BEFORE", date(2026, 12, 17))  # inside the old window, before the restart
    await env.long(ch, "AFTER", date(2026, 12, 22))
    # the original window's week 1 went out before the deploy: it stays as sent
    async with env.factory() as s:
        s.add(ScorecardSend(id=uuid.uuid4(), window_start=m.WINDOW_START, week=1, kind="weekly", delivered=True,
                            text="old week 1", payload={"kind": "weekly", "week": 1}))
        await s.commit()
    await _restart(env)

    # between the deploy and the restart no scorecard is due - not the old window's week 2 either
    assert await env.run(datetime(2026, 12, 21, 6, 0, tzinfo=timezone.utc)) is None
    assert await env.run(datetime(2026, 12, 28, 6, 0, tzinfo=timezone.utc)) == "sent"  # new week 1
    sends = sorted(await env.sends(), key=lambda s: s.window_start)
    assert [(s.window_start, s.week, s.text) for s in sends][0] == (m.WINDOW_START, 1, "old week 1")  # untouched
    new = sends[1]
    assert (new.window_start, new.week, new.kind) == (RESTART.start, 1, "weekly")
    assert new.payload["cards"][0]["long_published"] == 1  # BEFORE is not in the window
    assert new.payload["window"]["start"] == "2026-12-21" and new.payload["window"]["end"] == "2027-02-14"
    text = env.sent[-1]
    assert text.startswith("📊 YTSystem scorecard - week 1 of 8")
    assert "Window 2026-12-21 - 2027-02-14" in text and RESTART.restart_note() in text
    assert m.RESTART_REASON in text
    assert env.change_calls[-1] == (RESTART.start, date(2026, 12, 28))
    assert await env.run(datetime(2026, 12, 29, 6, 0, tzinfo=timezone.utc)) is None  # once per week


async def test_the_week8_report_of_the_restarted_window_states_the_restart(env):
    ch = await env.channel()
    for i in range(12):
        await env.long(ch, f"L{i}", RESTART.start + timedelta(days=3 * i))
    await env.long(ch, "OLD", date(2026, 12, 18))  # published before the restart: not judged
    await env.export(ch, [row(f"L{i}", published=_published(RESTART.start + timedelta(days=3 * i)), impressions=400)
                          for i in range(12)] + [row("OLD", published=_published(date(2026, 12, 18)), impressions=1)],
                     range_end=RESTART.end)
    await _restart(env)
    report = datetime.combine(RESTART.report_day, datetime.min.time(), tzinfo=timezone.utc) + timedelta(hours=6)
    assert await env.run(report) == "sent"
    (send,) = await env.sends()
    assert send.kind == "final" and send.window_start == RESTART.start
    card = send.payload["cards"][0]
    assert "OLD" not in card["kept_ids"] and card["counted"] == 12
    assert "week-8 decision report" in send.text and RESTART.restart_note() in send.text


async def test_an_export_must_cover_the_restarted_window(env):
    ch = await env.channel()
    await _restart(env)
    late = parse("İçerik 2026-12-22_2027-01-04 Mind Patterns.zip", make_zip([row("v1")]))
    async with env.factory() as s:
        with pytest.raises(StudioExportError, match="on or before 2026-12-21"):
            await sc.store_export(s, ch, "late.zip", late)
    ok = parse("İçerik 2026-12-21_2027-01-04 Mind Patterns.zip", make_zip([row("v1")]))
    async with env.factory() as s:
        await sc.store_export(s, ch, "ok.zip", ok)
