"""Spec 0017, AC-4 — scripts/map_actors.py gives every published long-form video its main actor
(or "no single actor"); the owner's corrections win and survive a re-run; an import spends no
Claude request without a new video and at most one with new videos. The import records each
video's kind. Real SQL on aiosqlite; Claude is faked."""

import contextlib
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import shared.notify as notify
from scripts import bootstrap_channels as setup
from scripts import import_published
from scripts import map_actors as M
from shared import actors as A
from shared.models import Channel, PublishedVideo, Video, VideoState

T0 = datetime(2026, 9, 1, tzinfo=timezone.utc)


@pytest.fixture
async def factory(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'actors-map.db'}")
    async with engine.begin() as conn:
        for table in (Channel.__table__, Video.__table__, PublishedVideo.__table__):
            await conn.run_sync(table.create)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture
def telegrams(monkeypatch):
    sent = []

    async def fake_notify(text):
        sent.append(text)
        return True

    monkeypatch.setattr(notify, "notify_telegram", fake_notify)
    return sent


async def _channel(factory):
    async with factory() as s:
        ch = Channel(id=uuid.uuid4(), slug="delta_ledger", name="Delta Ledger", niche="ai", status="paused")
        s.add(ch)
        await s.commit()
        return ch


async def _published(factory, ch, vid, title, kind="long", actor=None, by=None, i=0):
    async with factory() as s:
        s.add(PublishedVideo(channel_id=ch.id, youtube_video_id=vid, title=title, kind=kind, main_actor=actor,
                             main_actor_mapped_by=by, published_at=T0 + timedelta(days=i)))
        await s.commit()


async def _rows(factory):
    async with factory() as s:
        rows = (await s.execute(select(PublishedVideo))).scalars().all()
        return {r.youtube_video_id: (r.main_actor, r.main_actor_mapped_by) for r in rows}


class FakeClaude:
    def __init__(self, answers):
        self.answers = answers  # id -> actor | "none"
        self.batches = []

    async def __call__(self, items):
        self.batches.append([vid for vid, _ in items])
        return {vid: self.answers[vid] for vid, _ in items if vid in self.answers}


def _session_factory(factory):
    @contextlib.asynccontextmanager
    async def session():
        async with factory() as s:
            yield s

    return session


async def _map(factory, ch, claude, rules, max_requests=M.DEPLOY_REQUESTS):
    async with factory() as s:
        report = await M.map_channel(s, ch, rules, claude, max_requests=max_requests)
        await s.commit()
    return report


async def test_maps_every_long_form_row(factory):
    ch = await _channel(factory)
    await _published(factory, ch, "nvda1", "Why Nvidia Is Rehiring", i=1)
    await _published(factory, ch, "ind01", "The AI Jobs Number Everyone Misreads", i=2)
    await _published(factory, ch, "pipe1", "Intel's Fab Bet", i=3)
    await _published(factory, ch, "shrt1", "Nvidia in 30 seconds", kind="short", i=4)
    await _published(factory, ch, "nokind", "Why TSMC Raised Prices", kind=None, i=5)  # imported before 0017
    async with factory() as s:
        s.add(Video(id=uuid.uuid4(), channel="c", channel_id=ch.id, niche="ai", state=VideoState.PUBLISHED,
                    main_actor="Intel", youtube_video_id="pipe1"))
        await s.commit()
    claude = FakeClaude({"nvda1": "Nvidia", "ind01": "none", "nokind": "TSMC"})
    report = await _map(factory, ch, claude, A.ActorRules())
    rows = await _rows(factory)
    assert rows["nvda1"] == ("Nvidia", "auto")
    assert rows["ind01"] == (None, "auto")      # "no single actor"
    assert rows["pipe1"] == ("Intel", "pipeline")  # no request for a pipeline upload
    assert rows["nokind"] == ("TSMC", "auto")   # no kind yet counts as long-form (plan R-6)
    assert rows["shrt1"] == (None, None)        # a Short is never mapped
    assert claude.batches == [["nokind", "ind01", "nvda1"]]  # newest first (review round 1, M-1)
    assert report.unmapped_left == 0 and report.requests == 1


async def test_batches_and_deploy_request_cap(factory):
    ch = await _channel(factory)
    for i in range(M.BATCH * 3 + 5):
        await _published(factory, ch, f"v{i:03d}", f"Title {i}", i=i)
    claude = FakeClaude({f"v{i:03d}": "Nvidia" for i in range(M.BATCH * 4)})
    report = await _map(factory, ch, claude, A.ActorRules())
    assert len(claude.batches) == M.DEPLOY_REQUESTS and all(len(b) == M.BATCH for b in claude.batches)
    assert report.unmapped_left == 5
    # The budget goes to the newest rows - the ones the last-8 window reads (review round 1, M-1).
    newest = M.BATCH * 3 + 4
    assert claude.batches[0][:8] == [f"v{i:03d}" for i in range(newest, newest - 8, -1)]
    rows = await _rows(factory)
    assert sorted(vid for vid, (_, by) in rows.items() if by is None) == [f"v{i:03d}" for i in range(5)]


async def test_unanswered_id_stays_unmapped(factory):
    ch = await _channel(factory)
    await _published(factory, ch, "a", "A")
    await _published(factory, ch, "b", "B")
    claude = FakeClaude({"a": "  Nvidia  "})
    await _map(factory, ch, claude, A.ActorRules())
    assert await _rows(factory) == {"a": ("Nvidia", "auto"), "b": (None, None)}


async def test_owner_override_survives_rerun(factory):
    ch = await _channel(factory)
    await _published(factory, ch, "x1", "Why Google Missed", actor="Google", by="auto")
    await _published(factory, ch, "x2", "The Chip Glut")
    rules = A.ActorRules(overrides={"x1": "Alphabet", "x2": None})
    claude = FakeClaude({"x1": "Google", "x2": "Nvidia"})
    await _map(factory, ch, claude, rules)
    assert await _rows(factory) == {"x1": ("Alphabet", "owner"), "x2": (None, "owner")}
    assert claude.batches == []  # nothing left to ask
    # A re-run while the corrections are in the file never replaces them.
    await _map(factory, ch, claude, rules)
    assert await _rows(factory) == {"x1": ("Alphabet", "owner"), "x2": (None, "owner")}
    assert claude.batches == []
    # A correction the owner removed goes back to unmapped and is mapped again (review round 1, L-1).
    await _map(factory, ch, claude, A.ActorRules(overrides={"x2": None}))
    assert await _rows(factory) == {"x1": ("Google", "auto"), "x2": (None, "owner")}
    assert claude.batches == [["x1"]]


async def test_show_reads_without_request_or_write(factory, monkeypatch, capsys):
    ch = await _channel(factory)
    await _published(factory, ch, "x1", "Why Nvidia Is Rehiring", actor="Nvidia", by="auto")
    await _published(factory, ch, "x2", "The AI Jobs Number", actor=None, by="auto")
    await _published(factory, ch, "x3", "Not mapped yet")
    monkeypatch.setattr("shared.db.get_session", _session_factory(factory))

    async def no_claude(items):
        raise AssertionError("--show makes no request")

    assert await M.run(["delta_ledger", "--show"], classify=no_claude) == 0
    out = capsys.readouterr().out
    assert "x1  Nvidia" in out and "x2  no single actor" in out and "[not mapped]" in out
    assert "0 Claude request(s); 1 left unmapped" in out
    assert (await _rows(factory))["x3"] == (None, None)


async def test_import_without_new_rows_spends_nothing(factory, telegrams):
    ch = await _channel(factory)
    await _published(factory, ch, "old", "Old, unmapped")
    claude = FakeClaude({"old": "Nvidia"})
    await setup._map_new_actors("delta_ledger", ch.id, _session_factory(factory), added=0, classify=claude)
    assert claude.batches == [] and telegrams == []


async def test_import_with_new_rows_spends_at_most_one(factory, telegrams):
    ch = await _channel(factory)
    for i in range(M.BATCH + 7):
        await _published(factory, ch, f"n{i:03d}", f"New {i}", i=i)
    claude = FakeClaude({f"n{i:03d}": "Nvidia" for i in range(M.BATCH + 7)})
    await setup._map_new_actors("delta_ledger", ch.id, _session_factory(factory), added=M.BATCH + 7, classify=claude)
    assert len(claude.batches) == 1
    rows = await _rows(factory)
    assert sum(1 for _, by in rows.values() if by is None) == 7
    assert len(telegrams) == 1 and "7 published videos have no main actor" in telegrams[0]


async def test_import_hook_off_without_actor_rules(factory, telegrams):
    claude = FakeClaude({})
    await setup._map_new_actors("mind_patterns", uuid.uuid4(), _session_factory(factory), added=5, classify=claude)
    assert claude.batches == [] and telegrams == []


# --- the import records each video's kind (plan R-6) ---------------------------------------

def test_listing_carries_the_kind():
    listing = [{"id": "l1", "title": "Long", "timestamp": 1754006400, "_tab": "videos"},
               {"id": "s1", "title": "Short", "timestamp": 1754006400, "_tab": "shorts"},
               {"id": "u1", "title": "Unknown", "timestamp": 1754006400}]
    rows = import_published.list_published_with_kind("u", listing=lambda url: listing, page=lambda vid: {})
    assert [(r[0], r[3]) for r in rows] == [("l1", "long"), ("s1", "short"), ("u1", None)]
    assert import_published.list_published("u", listing=lambda url: listing, page=lambda vid: {}) == [r[:3] for r in rows]


async def test_import_stores_kind_and_fills_old_rows(factory):
    ch = await _channel(factory)
    await _published(factory, ch, "old", "Imported before 0017", kind=None)
    rows = [("old", "Imported before 0017", T0, "short"), ("new", "New long", T0, "long")]
    async with factory() as s:
        assert await import_published.import_rows(s, SimpleNamespace(id=ch.id), rows) == 1
        await s.commit()
    async with factory() as s:
        kinds = {r.youtube_video_id: r.kind for r in (await s.execute(select(PublishedVideo))).scalars().all()}
    assert kinds == {"old": "short", "new": "long"}
