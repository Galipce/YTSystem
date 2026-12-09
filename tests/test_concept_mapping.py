"""Spec 0013, AC-4 / AC-10 — scripts/map_concepts.py maps every published video and every
non-rejected pipeline video; the owner's corrections win; a pre-review video whose concept is
not on the list is rejected. Real SQL on aiosqlite; Claude is faked."""

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from scripts import map_concepts as M
from shared import concepts as C
from shared.models import Channel, PublishedVideo, StateTransition, Video, VideoState

CONCEPTS = C.load_concepts("mind_patterns")


@pytest.fixture
async def factory(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'map.db'}")
    async with engine.begin() as conn:
        for table in (Channel.__table__, Video.__table__, StateTransition.__table__, PublishedVideo.__table__):
            await conn.run_sync(table.create)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


async def _channel(factory):
    async with factory() as s:
        ch = Channel(id=uuid.uuid4(), slug="mind_patterns", name="MP", niche="psychology", status="paused")
        s.add(ch)
        await s.commit()
        return ch


async def _published(factory, ch, vid, title, concept=None, by=None):
    async with factory() as s:
        s.add(PublishedVideo(channel_id=ch.id, youtube_video_id=vid, title=title, concept=concept,
                             concept_mapped_by=by, published_at=datetime(2026, 9, 1, tzinfo=timezone.utc)))
        await s.commit()


async def _video(factory, ch, state, anchor, title="t", youtube_video_id=None):
    async with factory() as s:
        v = Video(id=uuid.uuid4(), channel="c", channel_id=ch.id, niche="n", state=state, concept_anchor=anchor,
                  title=title, youtube_video_id=youtube_video_id)
        s.add(v)
        await s.commit()
        return v.id


class FakeClaude:
    def __init__(self, answers):
        self.answers = answers  # id -> name | "none"
        self.batches = []

    async def __call__(self, items, concepts):
        self.batches.append([vid for vid, _ in items])
        return {vid: self.answers.get(vid, "none") for vid, _ in items}


async def _map(factory, ch, claude, overrides=None, max_requests=None):
    async with factory() as s:
        report = await M.map_channel(s, ch, CONCEPTS, overrides or {}, claude, max_requests=max_requests)
        await s.commit()
    return report


async def _rows(factory):
    async with factory() as s:
        return {r.youtube_video_id: (r.concept, r.concept_mapped_by)
                for r in (await s.execute(select(PublishedVideo))).scalars().all()}


async def test_maps_every_row(factory):
    ch = await _channel(factory)
    for i in range(45):  # more than one batch
        await _published(factory, ch, f"v{i:02d}", f"Title {i}")
    claude = FakeClaude({"v00": "Loss Aversion", "v01": "made-up concept", "v44": "the sunk cost effect"})
    report = await _map(factory, ch, claude)
    rows = await _rows(factory)
    assert len(claude.batches) == 2 and len(claude.batches[0]) == M.BATCH
    assert rows["v00"] == ("Loss Aversion", "auto")
    assert rows["v01"] == (None, "auto")  # off the list = "no listed concept"
    assert rows["v44"] == ("Sunk Cost Fallacy", "auto")
    assert all(by is not None for _, by in rows.values())
    assert report.unmapped_left == 0 and report.requests == 2
    assert report.unused == len(C.unused(CONCEPTS, set())) - 2


async def test_pipeline_anchor_used_first(factory):
    ch = await _channel(factory)
    await _published(factory, ch, "up1", "Loss aversion video")
    await _video(factory, ch, VideoState.PUBLISHED, "Loss Aversion", youtube_video_id="up1")
    claude = FakeClaude({})
    await _map(factory, ch, claude)
    assert (await _rows(factory))["up1"] == ("Loss Aversion", "pipeline")
    assert claude.batches == []  # no Claude request needed


async def test_owner_override_wins_and_survives_import(factory):
    ch = await _channel(factory)
    await _published(factory, ch, "a", "A")
    await _published(factory, ch, "b", "B")
    await _map(factory, ch, FakeClaude({"a": "Loss Aversion", "b": "Anchoring"}),
               overrides={"a": "Mental Accounting", "b": None})
    assert await _rows(factory) == {"a": ("Mental Accounting", "owner"), "b": (None, "owner")}
    # a later import run (overrides file unchanged or emptied) never replaces them
    await _published(factory, ch, "c", "C")
    claude = FakeClaude({"a": "Loss Aversion", "c": "Grit"})
    await _map(factory, ch, claude, max_requests=1)
    assert claude.batches == [["c"]]
    rows = await _rows(factory)
    assert rows["a"] == ("Mental Accounting", "owner") and rows["c"] == ("Grit", "auto")


async def test_a_mapped_row_is_never_asked_again(factory):
    """VERIFY round 1, F-1: a later import sends only the new rows to Claude; an automatic or
    pipeline mapping stays as it is."""
    ch = await _channel(factory)
    await _published(factory, ch, "a", "A", concept="Loss Aversion", by="auto")
    await _published(factory, ch, "p", "P", concept="Grit", by="pipeline")
    await _published(factory, ch, "n", "N", concept=None, by="auto")  # "no listed concept"
    await _published(factory, ch, "c", "C")
    claude = FakeClaude({"a": "Anchoring", "p": "Anchoring", "n": "Anchoring", "c": "Mental Accounting"})
    report = await _map(factory, ch, claude)
    assert claude.batches == [["c"]]
    assert report.requests == 1
    assert await _rows(factory) == {
        "a": ("Loss Aversion", "auto"), "p": ("Grit", "pipeline"), "n": (None, "auto"),
        "c": ("Mental Accounting", "auto"),
    }


def test_overrides_file_refuses_unknown_names(tmp_path):
    folder = tmp_path / "config" / "channels" / "mind_patterns"
    folder.mkdir(parents=True)
    (folder / "concept_overrides.yaml").write_text("overrides:\n  abc: Loss aversion\n  def: none\n", encoding="utf-8")
    assert M.load_overrides("mind_patterns", CONCEPTS, tmp_path) == {"abc": "Loss Aversion", "def": None}
    (folder / "concept_overrides.yaml").write_text("overrides:\n  abc: Invented Effect\n", encoding="utf-8")
    with pytest.raises(ValueError):
        M.load_overrides("mind_patterns", CONCEPTS, tmp_path)
    assert M.load_overrides("mind_patterns", CONCEPTS) == {}  # the shipped file is empty


async def test_pre_review_mapped_continues(factory):
    ch = await _channel(factory)
    listed = await _video(factory, ch, VideoState.SCRIPTED, "the sunk cost effect", title="x")  # an alias
    free = await _video(factory, ch, VideoState.ASSETS_READY, "loss aversion in hiring", title="y")
    claude = FakeClaude({str(free): "Loss Aversion"})
    await _map(factory, ch, claude)
    assert claude.batches == [[str(free)]]  # a listed name or alias needs no request
    async with factory() as s:
        a, b = await s.get(Video, listed), await s.get(Video, free)
    assert (a.state, a.concept_anchor) == (VideoState.SCRIPTED, "Sunk Cost Fallacy")
    assert (b.state, b.concept_anchor) == (VideoState.ASSETS_READY, "Loss Aversion")


async def test_pre_review_unmapped_rejected(factory):
    ch = await _channel(factory)
    pre = await _video(factory, ch, VideoState.IDEA, "Learned helplessness in depression", title="p")
    review = await _video(factory, ch, VideoState.PENDING_REVIEW, "Something clinical", title="r")
    report = await _map(factory, ch, FakeClaude({}))
    async with factory() as s:
        assert (await s.get(Video, pre)).state == VideoState.REJECTED
        assert (await s.get(Video, review)).state == VideoState.PENDING_REVIEW  # the owner decides at review
        [t] = (await s.execute(select(StateTransition))).scalars().all()
        assert t.video_id == pre and "not on the trusted list" in t.reason
    assert report.rejected == [pre]


async def test_dry_run_writes_nothing(factory, monkeypatch, capsys):
    import contextlib
    import shared.db as shared_db

    ch = await _channel(factory)
    await _published(factory, ch, "a", "A")

    @contextlib.asynccontextmanager
    async def session():
        async with factory() as s:
            yield s

    monkeypatch.setattr(shared_db, "get_session", session)
    assert await M.run(["mind_patterns", "--dry-run"], classify=FakeClaude({"a": "Grit"})) == 0
    assert (await _rows(factory))["a"] == (None, None)
    out = capsys.readouterr().out
    assert "a  Grit" in out and "dry run - nothing written" in out


class PartialClaude(FakeClaude):
    """Answers only the ids it was given an answer for - a truncated or sloppy reply - and
    echoes one id with the prompt's "id=" prefix."""

    async def __call__(self, items, concepts):
        self.batches.append([vid for vid, _ in items])
        return {(f"id={vid}" if vid == "b" else vid): self.answers[vid] for vid, _ in items if vid in self.answers}


async def test_missing_id_stays_unmapped_and_is_not_rejected(factory):
    """Review round 1, M-1: only an explicit answer maps a video."""
    ch = await _channel(factory)
    await _published(factory, ch, "a", "A")
    await _published(factory, ch, "b", "B")
    await _published(factory, ch, "c", "C")
    pre = await _video(factory, ch, VideoState.SCRIPTED, "free text concept", title="p")
    report = await _map(factory, ch, PartialClaude({"a": "Grit", "b": "none"}))
    rows = await _rows(factory)
    assert rows["a"] == ("Grit", "auto")
    assert rows["b"] == (None, "auto")  # explicit "none", read past the "id=" prefix
    assert rows["c"] == (None, None)  # not answered: still unmapped, asked again next run
    assert report.unmapped_left == 1
    async with factory() as s:
        assert (await s.get(Video, pre)).state == VideoState.SCRIPTED  # not answered: not rejected
    assert report.rejected == []


# --- review round 1, M-2 / L-5: the --import-published hook ----------------------------------


@pytest.fixture
def telegrams(monkeypatch):
    import shared.notify as notify

    sent = []

    async def fake_notify(text):
        sent.append(text)
        return True

    monkeypatch.setattr(notify, "notify_telegram", fake_notify)
    return sent


def _session_factory(factory):
    import contextlib

    @contextlib.asynccontextmanager
    async def session():
        async with factory() as s:
            yield s

    return session


async def test_import_hook_maps_new_rows_with_one_request(factory, telegrams):
    from scripts import bootstrap_channels as setup

    ch = await _channel(factory)
    for i in range(45):  # more than one batch: the rest waits for the next run
        await _published(factory, ch, f"n{i:02d}", f"New {i}")
    claude = FakeClaude({"n00": "Grit"})
    await setup._map_new_imports("mind_patterns", ch.id, _session_factory(factory), classify=claude)
    rows = await _rows(factory)
    assert len(claude.batches) == 1  # one Claude request at most per import run
    assert rows["n00"] == ("Grit", "auto")
    assert sum(1 for _, by in rows.values() if by is None) == 45 - M.BATCH
    assert len(telegrams) == 1 and f"{45 - M.BATCH} published videos left unmapped" in telegrams[0]


async def test_import_hook_failure_keeps_the_import(factory, telegrams, capsys):
    from scripts import bootstrap_channels as setup

    ch = await _channel(factory)
    await _published(factory, ch, "x", "X")

    async def broken(items, concepts):
        raise RuntimeError("claude_text unreachable")

    await setup._map_new_imports("mind_patterns", ch.id, _session_factory(factory), classify=broken)
    assert await _rows(factory) == {"x": (None, None)}  # imported row still there, unmapped
    assert "concept mapping failed" in capsys.readouterr().out
    assert len(telegrams) == 1 and "mapping after the import failed" in telegrams[0]


async def test_import_hook_without_concept_list_makes_no_request(factory, telegrams):
    from scripts import bootstrap_channels as setup

    claude = FakeClaude({})
    await setup._map_new_imports("delta_ledger", uuid.uuid4(), _session_factory(factory), classify=claude)
    assert claude.batches == [] and telegrams == []
