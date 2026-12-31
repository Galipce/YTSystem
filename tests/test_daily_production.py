"""Spec 0011 — daily production per channel: one video at a time, replaced on a gate failure,
at most 2 a day to review, nothing new while 2 wait for the owner.

The limits run as real SQL against aiosqlite (channels, videos, state_transitions); arq's
enqueue is faked. Gate points run with the fakes their own tests use."""

import ast
import contextlib
import inspect
import logging
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import shared.db as shared_db
from shared import queue as queue_module
from shared.config import settings
from shared.models import Channel, PublishedVideo, StateTransition, Video, VideoState

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 15, 15, 0, tzinfo=timezone.utc)


# --- harness ------------------------------------------------------------------------------


class DB:
    def __init__(self, factory, enqueued):
        self.factory = factory
        self.enqueued = enqueued

    @contextlib.asynccontextmanager
    async def session(self):
        async with self.factory() as session:
            yield session

    async def channel(self, slug="mind_patterns", status="active"):
        async with self.factory() as s:
            ch = Channel(id=uuid.uuid4(), slug=slug, name=slug, niche="psychology", status=status)
            s.add(ch)
            await s.commit()
            return ch.id

    async def video(self, channel_id, state, reviewed_at=None, rejected_at=None, **extra):
        """A video in `state`; `reviewed_at` adds its PENDING_REVIEW transition at that time."""
        async with self.factory() as s:
            v = Video(id=uuid.uuid4(), channel="c", channel_id=channel_id, niche="n", state=state,
                      created_at=extra.pop("created_at", NOW - timedelta(days=1)),
                      updated_at=NOW - timedelta(days=1), **extra)
            s.add(v)
            if reviewed_at is not None:
                s.add(StateTransition(id=uuid.uuid4(), video_id=v.id, from_state=VideoState.ASSEMBLED,
                                      to_state=VideoState.PENDING_REVIEW, reason="metadata_gen",
                                      created_at=reviewed_at))
            if rejected_at is not None:
                s.add(StateTransition(id=uuid.uuid4(), video_id=v.id, from_state=VideoState.ASSEMBLED,
                                      to_state=VideoState.REJECTED, reason="quality_gate: BLOCKED",
                                      created_at=rejected_at))
            await s.commit()
            return v.id

    async def get(self, video_id):
        async with self.factory() as s:
            return await s.get(Video, video_id)

    async def transitions(self, video_id):
        from sqlalchemy import select

        async with self.factory() as s:
            rows = await s.execute(select(StateTransition).where(StateTransition.video_id == video_id))
            return list(rows.scalars())

    def ideas(self):
        return [args[0] for name, args, q in self.enqueued if name == "generate_idea"]


@pytest.fixture
async def db(tmp_path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'production.db'}")
    async with engine.begin() as conn:
        # PublishedVideo: spec 0013 - production_hold counts the concepts its rows use.
        for table in (Channel.__table__, Video.__table__, StateTransition.__table__, PublishedVideo.__table__):
            await conn.run_sync(table.create)
    enqueued = []

    async def fake_enqueue(function_name, *args, queue_name=None, **kwargs):
        enqueued.append((function_name, args, queue_name))

    harness = DB(async_sessionmaker(engine, expire_on_commit=False), enqueued)
    monkeypatch.setattr(shared_db, "get_session", harness.session)
    monkeypatch.setattr(queue_module, "enqueue", fake_enqueue)
    monkeypatch.setattr(settings, "production_in_flight_limit", 1)
    monkeypatch.setattr(settings, "daily_review_limit", 2)
    monkeypatch.setattr(settings, "waiting_review_limit", 2)
    yield harness
    await engine.dispose()


async def trigger(channel_id, now=NOW):
    return await queue_module.trigger_idea_gen_if_room(channel_id, now=now)


# --- AC-1: one at a time ------------------------------------------------------------------


@pytest.mark.parametrize("state", list(queue_module.IN_PRODUCTION_STATES))
async def test_one_in_production_holds_the_channel(db, state):
    ch = await db.channel()
    await db.video(ch, VideoState(state))
    assert await trigger(ch) == 0
    assert db.ideas() == []


async def test_another_channel_is_not_held(db):
    busy = await db.channel("mind_patterns")
    idle = await db.channel("delta_ledger")
    await db.video(busy, VideoState.IDEA)
    assert await trigger(idle) == 1
    assert db.ideas() == [str(idle)]


async def test_idea_gen_does_nothing_when_held(db, monkeypatch):
    from services.idea_gen import generator as idea_gen
    from services.idea_gen import main as idea_main

    ch = await db.channel()
    await db.video(ch, VideoState.SCRIPTED)

    class NoClaude:
        def __init__(self, *a, **k):
            raise AssertionError("no Claude request when the channel is held")

    monkeypatch.setattr(idea_gen, "get_session", db.session)
    monkeypatch.setattr(idea_gen, "LLMClient", NoClaude)
    assert await idea_gen.run_idea_gen(ch) is None
    assert idea_main.WorkerSettings.max_jobs == 1  # two queued jobs run one after the other


async def test_revival_waits_for_room(db, monkeypatch):
    from scheduler import main as scheduler

    roomy = await db.channel("mind_patterns")
    busy = await db.channel("delta_ledger")
    await db.video(busy, VideoState.IDEA)
    rejected = []
    # Plan 0013, A-5: each carries a listed, unused concept, as a revivable video must (spec 0013, H-1).
    for ch, concept in ((roomy, "Grit"), (roomy, "Flow"), (busy, "Grit")):
        vid = await db.video(ch, VideoState.REJECTED, assets_manifest={"scenes": []}, created_at=NOW,
                             concept_anchor=concept)
        async with db.factory() as s:
            s.add(StateTransition(id=uuid.uuid4(), video_id=vid, from_state=VideoState.ASSEMBLED,
                                  to_state=VideoState.REJECTED,
                                  reason="quality_gate: edit_coherence failed (x)", created_at=NOW))
            await s.commit()
        rejected.append(vid)
    monkeypatch.setattr(scheduler, "get_session", db.session)
    monkeypatch.setattr(settings, "coherence_revive_created_after", "2026-01-01")
    monkeypatch.setattr(scheduler, "COHERENCE_REVIVE_PER_TICK", 5)

    async def fake_enqueue(function_name, *args, queue_name=None, **kwargs):
        db.enqueued.append((function_name, args, queue_name))

    async def no_idea_job(_queue):
        return 0

    monkeypatch.setattr(scheduler, "queue_depth", no_idea_job)
    monkeypatch.setattr(scheduler, "enqueue", fake_enqueue)
    await scheduler.revive_coherence_rejects(None)
    states = [(await db.get(v)).state for v in rejected]
    # one revived for the channel with room, none for the busy channel
    assert states.count(VideoState.ORIGINALITY_PASSED) == 1
    assert states[2] == VideoState.REJECTED
    assert [e[0] for e in db.enqueued] == ["generate_assets"]


# --- AC-2: next one at once ---------------------------------------------------------------


def _metadata_run(monkeypatch, answers, recorder, channel_id=None):
    from services.metadata_gen import generator as metadata_gen
    from tests.test_metadata_validation_gen import REAL_LOCALIZATIONS, GOOD_LOCAL, ScriptedLLM
    from tests.test_synthetic_media_disclosure import _assembled_video, _FakeSession, _wire

    video = _assembled_video()
    if channel_id is not None:
        video.channel_id = channel_id  # a real, active channel row (spec 0011, M-3)
    session = _FakeSession(video)
    _wire(monkeypatch, session)
    monkeypatch.setattr(metadata_gen, "LLMClient", ScriptedLLM(answers, [GOOD_LOCAL] * 3))
    monkeypatch.setattr(metadata_gen, "_generate_localizations", REAL_LOCALIZATIONS)
    monkeypatch.setattr(metadata_gen, "trigger_idea_gen_if_room", recorder)
    return metadata_gen, video, session


async def test_reaching_review_queues_one_idea_for_that_channel(db, monkeypatch):
    from tests.test_metadata_validation_gen import GOOD

    metadata_gen, video, _ = _metadata_run(monkeypatch, [GOOD], queue_module.trigger_idea_gen_if_room,
                                         channel_id=await db.channel())
    await metadata_gen.run_metadata_gen()
    assert video.state == VideoState.PENDING_REVIEW
    assert db.ideas() == [str(video.channel_id)]  # exactly one, for that channel, in the same step


# --- AC-3: daily limit --------------------------------------------------------------------


async def test_daily_limit_boundary_and_midnight(db):
    ch = await db.channel()
    # uploaded videos: counted by their review day, never waiting
    await db.video(ch, VideoState.UPLOADED, reviewed_at=NOW.replace(hour=1))
    await db.video(ch, VideoState.UPLOADED, reviewed_at=NOW.replace(hour=0, minute=0) - timedelta(seconds=1))
    assert await trigger(ch) == 1  # 1 today (the other was yesterday 23:59:59)
    await db.video(ch, VideoState.UPLOADED, reviewed_at=NOW.replace(hour=9))
    db.enqueued.clear()
    assert await trigger(ch) == 0  # 2 today
    assert await trigger(ch, now=NOW.replace(hour=23, minute=59)) == 0
    assert await trigger(ch, now=NOW.replace(hour=0, minute=5) + timedelta(days=1)) == 1  # next UTC day


async def test_a_video_reviewed_twice_in_a_day_counts_once(db):
    """VERIFY round 1, F-1: the daily count is distinct videos - a video reaching review twice the
    same day (a metadata re-run) must not hold the channel one video early."""
    ch = await db.channel()
    vid = await db.video(ch, VideoState.UPLOADED, reviewed_at=NOW.replace(hour=1))
    async with db.factory() as s:
        s.add(StateTransition(id=uuid.uuid4(), video_id=vid, from_state=VideoState.ASSEMBLED,
                              to_state=VideoState.PENDING_REVIEW, reason="metadata_gen (re-run)",
                              created_at=NOW.replace(hour=2)))
        await s.commit()
    assert await trigger(ch) == 1  # one video today, not two


async def test_videos_dropped_by_a_gate_do_not_count(db):
    ch = await db.channel()
    await db.video(ch, VideoState.REJECTED, rejected_at=NOW.replace(hour=2))
    await db.video(ch, VideoState.REJECTED, rejected_at=NOW.replace(hour=3))
    await db.video(ch, VideoState.UPLOADED, reviewed_at=NOW.replace(hour=4))
    assert await trigger(ch) == 1
    # a video the owner rejected after review still counts on its review day (spec R-3)
    await db.video(ch, VideoState.REJECTED, reviewed_at=NOW.replace(hour=5))
    db.enqueued.clear()
    assert await trigger(ch) == 0


# --- AC-4: waiting limit ------------------------------------------------------------------


async def test_waiting_limit_boundary(db):
    ch = await db.channel()
    yesterday = NOW - timedelta(days=1)
    await db.video(ch, VideoState.PENDING_REVIEW, reviewed_at=yesterday)
    assert await trigger(ch) == 1  # 1 waiting
    await db.video(ch, VideoState.APPROVED, reviewed_at=yesterday)
    db.enqueued.clear()
    assert await trigger(ch) == 0  # 2 waiting (in review + approved, not uploaded)


async def test_the_tick_starts_one_after_an_upload(db, monkeypatch):
    from scheduler import main as scheduler

    ch = await db.channel()
    yesterday = NOW - timedelta(days=1)
    await db.video(ch, VideoState.PENDING_REVIEW, reviewed_at=yesterday)
    approved = await db.video(ch, VideoState.APPROVED, reviewed_at=yesterday)

    async def depth(_queue):
        return 0

    async def no_alert(_text):
        return True

    async def no_stranded(_session, _now):
        return None

    monkeypatch.setattr(scheduler, "get_session", db.session)
    monkeypatch.setattr(scheduler, "queue_depth", depth)
    monkeypatch.setattr(scheduler, "notify_telegram", no_alert)
    monkeypatch.setattr(scheduler, "_release_stranded", no_stranded)

    async def no_enqueue(*a, **k):
        return None

    monkeypatch.setattr(scheduler, "enqueue", no_enqueue)
    monkeypatch.setattr(queue_module, "datetime", _Frozen)  # the sweep reads the clock itself

    await scheduler.self_heal_pipeline(None)
    assert db.ideas() == []  # held: 2 waiting
    async with db.factory() as s:
        (await s.get(Video, approved)).state = VideoState.UPLOADED
        await s.commit()
    await scheduler.self_heal_pipeline(None)  # the next 10-minute check
    assert db.ideas() == [str(ch)]


# --- spec 0030, AC-6: what starts the fact check ---------------------------------------------


class _NaiveNow(datetime):
    """SQLite gives times back without a zone; the sweep compares them with its own clock."""

    @classmethod
    def now(cls, tz=None):
        return NOW.replace(tzinfo=None)


@pytest.mark.parametrize("facts, manifest, started", [
    ({"status": "waiting", "next_try_at": "2026-12-15T00:00:00Z"}, None, ["check_facts"]),
    (None, None, ["check_facts"]),
    ({"status": "waiting", "next_try_at": "2999-01-01T00:00:00Z"}, None, []),
    ({"status": "passed", "next_try_at": None}, None, ["generate_assets"]),
    (None, {"scenes": []}, ["generate_assets"]),
])
async def test_the_sweep_starts_the_fact_check_that_is_due(db, monkeypatch, facts, manifest, started):
    from scheduler import main as scheduler

    ch = await db.channel()
    narrated = {} if manifest is None else {"assets_manifest": manifest}  # an explicit None is stored as JSON null (B-58)
    await db.video(ch, VideoState.ORIGINALITY_PASSED, script="s", fact_check=facts, **narrated)
    jobs = []

    async def depth(_queue):
        return 0

    async def quiet(*_a, **_k):
        return True

    async def record(name, *args, queue_name=None, **kwargs):
        jobs.append((name, queue_name))

    monkeypatch.setattr(scheduler, "get_session", db.session)
    monkeypatch.setattr(scheduler, "queue_depth", depth)
    monkeypatch.setattr(scheduler, "notify_telegram", quiet)
    monkeypatch.setattr(scheduler, "_release_stranded", quiet)
    monkeypatch.setattr(scheduler, "_retry_blocked_script", quiet)
    monkeypatch.setattr(scheduler, "enqueue", record)
    monkeypatch.setattr(scheduler, "datetime", _NaiveNow)
    monkeypatch.setattr(queue_module, "datetime", _Frozen)
    await scheduler.self_heal_pipeline(None)
    queues = {"check_facts": "script_gen", "generate_assets": "asset_gen"}
    assert jobs == [(name, queues[name]) for name in started]


async def test_an_originality_pass_starts_the_fact_check(db, monkeypatch):
    from services.originality_gate import checker
    from services.script_gen.main import WorkerSettings

    ch = await db.channel()
    vid = await db.video(ch, VideoState.SCRIPTED, script="s")
    jobs = []

    async def claim(_s, *conds):
        return vid

    async def record(name, queue, *_a):
        jobs.append((name, queue))

    class Model:
        def encode(self, text, normalize_embeddings=False):
            return [1.0]

    monkeypatch.setattr(checker, "get_session", db.session)
    monkeypatch.setattr(checker, "claim_oldest_video", claim)
    monkeypatch.setattr(checker, "_model", lambda: Model())
    monkeypatch.setattr(checker, "enqueue_up_to", record)
    await checker.run_originality_gate()
    video = await db.get(vid)
    assert video.state == VideoState.ORIGINALITY_PASSED and video.fact_check["status"] == "waiting"
    assert jobs == [("check_facts", "script_gen")]
    assert WorkerSettings.queue_name == "script_gen"
    assert "check_facts" in [f.__name__ for f in WorkerSettings.functions]


# --- AC-5: originality --------------------------------------------------------------------


async def test_originality_failure_rejects_and_queues_a_new_idea(monkeypatch):
    from services.originality_gate import checker

    video = SimpleNamespace(id=uuid.uuid4(), channel_id=uuid.uuid4(), script="same words",
                            state=VideoState.SCRIPTED, originality_score=None, claimed_at="c")

    class Rows:
        def all(self):
            return [(uuid.uuid4(), "same words", "Older video")]

    class Session:
        added = []

        async def get(self, model, key):
            return video

        async def execute(self, stmt):
            return Rows()

        def add(self, row):
            self.added.append(row)

        async def commit(self):
            pass

    session = Session()

    @contextlib.asynccontextmanager
    async def get_session():
        yield session

    async def claim(_s, *conds):
        return video.id

    class Model:
        def encode(self, text, normalize_embeddings=False):
            return np.ones(4)

    triggered, assets = [], []

    async def record_trigger(channel_id):
        triggered.append(channel_id)
        return 1

    async def record_assets(*args):
        assets.append(args)

    monkeypatch.setattr(checker, "get_session", get_session)
    monkeypatch.setattr(checker, "claim_oldest_video", claim)
    monkeypatch.setattr(checker, "_model", lambda: Model())
    monkeypatch.setattr(checker, "trigger_idea_gen_if_room", record_trigger)
    monkeypatch.setattr(checker, "enqueue_up_to", record_assets)

    result = await checker.run_originality_gate()
    assert result["passed"] is False
    assert video.state == VideoState.REJECTED
    row = session.added[-1]
    assert row.to_state == VideoState.REJECTED
    assert "score=0.0" in row.reason and "REJECTED (new idea queued)" in row.reason
    assert triggered == [video.channel_id] and assets == []


async def test_a_blocked_script_from_before_is_retired_not_rewritten(db):
    from scheduler import main as scheduler

    ch = await db.channel()
    vid = await db.video(ch, VideoState.SCRIPTED, originality_score=41.0, script="old script",
                         concept_anchor="Cialdini")
    async with db.factory() as s:
        await scheduler._retry_blocked_script(s, NOW)
    video = await db.get(vid)
    assert video.state == VideoState.REJECTED
    assert video.script == "old script"  # not cleared for a rewrite
    reasons = [t.reason for t in await db.transitions(vid)]
    assert any("retired without a rewrite" in r for r in reasons)
    assert [e[0] for e in db.enqueued] == ["generate_idea"]  # no generate_script
    assert db.ideas() == [str(ch)]  # for its own channel


# --- AC-6: quality ------------------------------------------------------------------------


def test_quality_reject_starts_the_next_under_the_limits():
    """quality_gate rejects as before (thresholds untouched) and hands the channel to
    trigger_idea_gen_if_room - the one function that applies the spec 0011 limits."""
    from services.quality_gate import generator as quality_gate

    tree = ast.parse(inspect.getsource(quality_gate.run_quality_gate).lstrip())
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
             and getattr(n.func, "id", None) == "trigger_idea_gen_if_room"]
    assert len(calls) == 1
    assert ast.unparse(calls[0].args[0]) == "video.channel_id"
    assert quality_gate.trigger_idea_gen_if_room is queue_module.trigger_idea_gen_if_room


# --- AC-7: metadata blocked ---------------------------------------------------------------


async def test_blocked_metadata_is_rejected_not_reviewed(db, monkeypatch):
    from tests.test_metadata_validation_gen import GOOD, broken

    bad = broken(title_variants=[{"text": "w" * 120, "keyword": "", "rationale": "r"}, GOOD["title_variants"][1]])
    metadata_gen, video, session = _metadata_run(monkeypatch, [bad, bad], queue_module.trigger_idea_gen_if_room,
                                               channel_id=await db.channel())
    await metadata_gen.run_metadata_gen()
    assert video.state == VideoState.REJECTED
    row = session.added[-1]
    assert row.to_state == VideoState.REJECTED
    assert "blocked: title_variants[0].text: 120 > 100 characters" in row.reason
    assert video.metadata_titles == bad["title_variants"]  # stored for the history
    assert db.ideas() == [str(video.channel_id)]


async def test_warnings_still_reach_review(db, monkeypatch):
    from tests.test_metadata_validation_gen import GOOD, broken

    warn = broken(tags=[f"tag{i}" for i in range(9)])  # a channel rule (10-15 tags), not a hard limit
    metadata_gen, video, session = _metadata_run(monkeypatch, [warn], queue_module.trigger_idea_gen_if_room)
    await metadata_gen.run_metadata_gen()
    assert video.metadata_validation["status"] == "warnings"
    assert video.state == VideoState.PENDING_REVIEW
    assert session.added[-1].to_state == VideoState.PENDING_REVIEW


# --- AC-8: owner's reject -----------------------------------------------------------------


async def _reject(db, monkeypatch, video_id):
    import dashboard.app.main as dashboard

    monkeypatch.setattr(dashboard, "get_session", db.session)
    monkeypatch.setattr(queue_module, "datetime", _Frozen)
    await dashboard.reject_video(str(video_id), reason="not good enough")


class _Frozen(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW if tz is None else NOW.astimezone(tz)


async def test_owner_reject_starts_the_next(db, monkeypatch):
    ch = await db.channel()
    vid = await db.video(ch, VideoState.PENDING_REVIEW, reviewed_at=NOW.replace(hour=8))
    await _reject(db, monkeypatch, vid)
    assert (await db.get(vid)).state == VideoState.REJECTED
    assert db.ideas() == [str(ch)]


async def test_owner_reject_after_the_days_two_waits_for_midnight(db, monkeypatch):
    ch = await db.channel()
    await db.video(ch, VideoState.UPLOADED, reviewed_at=NOW.replace(hour=7))
    vid = await db.video(ch, VideoState.PENDING_REVIEW, reviewed_at=NOW.replace(hour=8))
    await _reject(db, monkeypatch, vid)
    assert db.ideas() == []
    assert await trigger(ch, now=NOW.replace(hour=0, minute=1) + timedelta(days=1)) == 1


# --- AC-9: temporary failures -------------------------------------------------------------


async def test_a_temporary_failure_keeps_the_video_and_starts_nothing(db):
    """A failed job leaves its video in its stage (stage_alert re-raises; nothing moves it),
    so the channel stays held; and only gate or review points may start a replacement."""
    ch = await db.channel()
    vid = await db.video(ch, VideoState.ORIGINALITY_PASSED)  # asset_gen failed: Claude time-out
    assert await trigger(ch) == 0
    assert (await db.get(vid)).state == VideoState.ORIGINALITY_PASSED

    callers = set()
    for path in ROOT.rglob("*.py"):
        parts = set(path.relative_to(ROOT).parts)
        if parts & {"tests", ".git", "alembic"}:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "trigger_idea_gen_if_room":
                callers.add(path.relative_to(ROOT).as_posix())
    assert callers == {
        "dashboard/app/main.py",               # owner's reject
        "scheduler/main.py",                   # 10-minute sweep, cron backstop, retired blocked script
        "services/metadata_gen/generator.py",  # reached review / metadata blocked
        "services/originality_gate/checker.py",
        "services/quality_gate/generator.py",
        "services/script_gen/facts.py",        # spec 0030: a wrong fact that could not be corrected
        "services/script_gen/generator.py",    # spec 0014: format rules still broken after one rewrite (plan R-1)
    }


# --- AC-10: visible holds -----------------------------------------------------------------


async def test_a_hold_is_logged_with_channel_and_limit(db, caplog):
    ch = await db.channel("mind_patterns")
    other = await db.channel("delta_ledger")
    await db.video(other, VideoState.IDEA)
    await db.video(ch, VideoState.UPLOADED, reviewed_at=NOW.replace(hour=1))
    await db.video(ch, VideoState.UPLOADED, reviewed_at=NOW.replace(hour=2))
    with caplog.at_level(logging.INFO, logger="shared.queue"):
        await trigger(ch)
        await trigger(other)  # in production: the normal case, silent
    held = [r.getMessage() for r in caplog.records if "idea_gen held" in r.getMessage()]
    assert held == ["idea_gen held: channel=mind_patterns daily limit: 2 reached review today (UTC), limit 2"]

    caplog.clear()
    yesterday = NOW - timedelta(days=1)
    waiting_ch = await db.channel("third")
    await db.video(waiting_ch, VideoState.PENDING_REVIEW, reviewed_at=yesterday)
    await db.video(waiting_ch, VideoState.APPROVED, reviewed_at=yesterday)
    with caplog.at_level(logging.INFO, logger="shared.queue"):
        await trigger(waiting_ch)
    assert [r.getMessage() for r in caplog.records] == [
        "idea_gen held: channel=third waiting limit: 2 waiting for the owner, limit 2"
    ]


# --- review round 1 (fix-1) ---------------------------------------------------------------


async def test_revival_waits_for_a_running_idea_job(db, monkeypatch):
    """M-1: an idea job past its hold check but still waiting for Claude has no row yet; arq keeps
    it in its queue until it finishes, so a non-empty idea_gen queue skips the revival."""
    from scheduler import main as scheduler

    ch = await db.channel()
    vid = await db.video(ch, VideoState.REJECTED, assets_manifest={"scenes": []}, created_at=NOW)
    async with db.factory() as s:
        s.add(StateTransition(id=uuid.uuid4(), video_id=vid, from_state=VideoState.ASSEMBLED,
                              to_state=VideoState.REJECTED,
                              reason="quality_gate: edit_coherence failed (x)", created_at=NOW))
        await s.commit()
    depths = []

    async def idea_job_running(queue):
        depths.append(queue)
        return 1

    monkeypatch.setattr(scheduler, "get_session", db.session)
    monkeypatch.setattr(scheduler, "queue_depth", idea_job_running)
    monkeypatch.setattr(settings, "coherence_revive_created_after", "2026-01-01")
    await scheduler.revive_coherence_rejects(None)
    assert depths == ["idea_gen"]
    assert (await db.get(vid)).state == VideoState.REJECTED
    assert db.enqueued == []


async def test_a_blocked_approval_does_not_count_as_waiting(db):
    """M-2: an approved video whose metadata is blocked is never uploaded (the uploader never
    claims it), so it cannot hold the channel forever."""
    ch = await db.channel()
    yesterday = NOW - timedelta(days=1)
    await db.video(ch, VideoState.PENDING_REVIEW, reviewed_at=yesterday)
    await db.video(ch, VideoState.APPROVED, reviewed_at=yesterday,
                   metadata_validation={"status": "blocked", "hard": ["x"], "warnings": []})
    assert await trigger(ch) == 1
    db.enqueued.clear()
    await db.video(ch, VideoState.APPROVED, reviewed_at=yesterday,
                   metadata_validation={"status": "warnings", "hard": [], "warnings": ["w"]})
    assert await trigger(ch) == 0  # an uploadable approval still waits


@pytest.mark.parametrize("status", ["paused", "placeholder"])
async def test_a_channel_that_is_not_active_is_held_even_after_an_owner_reject(db, monkeypatch, status):
    """M-3: requirement 1 - a paused or placeholder channel has none in production."""
    ch = await db.channel(status=status)
    vid = await db.video(ch, VideoState.PENDING_REVIEW, reviewed_at=NOW - timedelta(days=1))
    await _reject(db, monkeypatch, vid)
    assert (await db.get(vid)).state == VideoState.REJECTED
    assert db.ideas() == []
    async with db.factory() as s:
        assert await queue_module.production_hold(s, ch, NOW) == f"channel not active ({status})"


async def test_a_reject_is_saved_even_when_the_next_video_cannot_be_started(db, monkeypatch):
    """L-1: Redis down after the reject is saved - no error for the owner; the sweep starts the
    next video later."""
    import dashboard.app.main as dashboard

    ch = await db.channel()
    vid = await db.video(ch, VideoState.PENDING_REVIEW, reviewed_at=NOW - timedelta(days=1))

    async def redis_down(*args, **kwargs):
        raise ConnectionError("redis unreachable")

    monkeypatch.setattr(queue_module, "enqueue", redis_down)
    monkeypatch.setattr(dashboard, "get_session", db.session)
    monkeypatch.setattr(queue_module, "datetime", _Frozen)
    reply = await dashboard.reject_video(str(vid), reason="not good enough")
    assert reply.status_code == 303
    assert (await db.get(vid)).state == VideoState.REJECTED


async def test_another_channel_at_the_waiting_limit_does_not_hold_this_one(db):
    """L-2: the waiting count is per channel."""
    full = await db.channel("mind_patterns")
    free = await db.channel("delta_ledger")
    yesterday = NOW - timedelta(days=1)
    await db.video(full, VideoState.PENDING_REVIEW, reviewed_at=yesterday)
    await db.video(full, VideoState.APPROVED, reviewed_at=yesterday)
    assert await trigger(full) == 0
    assert await trigger(free) == 1
    assert db.ideas() == [str(free)]


async def test_a_review_at_exactly_midnight_counts_for_the_new_day(db):
    """L-2: the day starts at 00:00:00 UTC inclusive."""
    ch = await db.channel()
    midnight = NOW.replace(hour=0, minute=0, second=0, microsecond=0)
    await db.video(ch, VideoState.UPLOADED, reviewed_at=midnight)
    await db.video(ch, VideoState.UPLOADED, reviewed_at=midnight + timedelta(hours=1))
    assert await trigger(ch) == 0  # both count today: the one at 00:00:00 is not yesterday's


# --- Spec 0013, AC-5: running low on unused concepts -------------------------------------------


def _small_list(n, extra_clinical=True):
    from shared.concepts import Concept

    out = [Concept(f"Concept {i}", (), "A. Author", "A Work", 2000, "decisions") for i in range(n)]
    if extra_clinical:  # an entry outside the allowed areas never counts as unused
        out.append(Concept("Old Clinical Topic", (), "B. Author", "B Work", 1990, "clinical"))
    return out


@pytest.fixture
def telegrams(monkeypatch):
    import shared.notify as notify

    sent = []

    async def fake_notify(text):
        sent.append(text)
        return True

    monkeypatch.setattr(notify, "notify_telegram", fake_notify)
    return sent


async def test_low_concepts_alert_once_per_day(db, monkeypatch, telegrams):
    from shared import concepts as C

    monkeypatch.setattr(C, "load_concepts", lambda slug, root=None: _small_list(9))
    ch = await db.channel()
    assert await trigger(ch) == 1
    assert await trigger(ch, now=NOW + timedelta(minutes=10)) == 1
    assert len(telegrams) == 1 and "9 unused concepts" in telegrams[0]
    # a restart forgets nothing: the day is in Postgres, not in the process
    assert await trigger(ch, now=NOW + timedelta(hours=3)) == 1
    assert len(telegrams) == 1
    # the next UTC day gets its own alert
    assert await trigger(ch, now=NOW + timedelta(days=1)) == 1
    assert len(telegrams) == 2


async def test_no_alert_at_ten(db, monkeypatch, telegrams):
    from shared import concepts as C

    monkeypatch.setattr(C, "load_concepts", lambda slug, root=None: _small_list(10))
    ch = await db.channel()
    assert await trigger(ch) == 1
    assert telegrams == []


async def test_zero_concepts_holds_without_request(db, monkeypatch, telegrams, caplog):
    from services.idea_gen import generator as idea_gen
    from shared import concepts as C

    monkeypatch.setattr(C, "load_concepts", lambda slug, root=None: _small_list(0))
    ch = await db.channel()
    caplog.set_level(logging.INFO)
    assert await trigger(ch) == 0
    assert db.ideas() == []
    assert "no unused concept left" in caplog.text
    assert len(telegrams) == 1 and "0 unused concepts" in telegrams[0]

    class NoClaude:
        def __init__(self, *a, **k):
            raise AssertionError("no Claude request without an unused concept")

    monkeypatch.setattr(idea_gen, "get_session", db.session)
    monkeypatch.setattr(idea_gen, "LLMClient", NoClaude)
    assert await idea_gen.run_idea_gen(ch) is None


async def test_channel_without_concept_list_is_never_held_for_concepts(db, telegrams):
    ch = await db.channel("delta_ledger")
    assert await trigger(ch) == 1
    assert telegrams == []


async def test_low_alert_day_is_claimed_once_under_concurrency(db, monkeypatch, telegrams):
    """Review round 1, L-1: two triggers that both read the old day still send one alert."""
    import asyncio

    from shared import concepts as C

    monkeypatch.setattr(C, "load_concepts", lambda slug, root=None: _small_list(3))
    ch = await db.channel()

    async def one():
        async with db.factory() as s:
            return await queue_module.alert_if_concepts_low(s, ch, NOW)

    assert sorted(await asyncio.gather(one(), one(), one())) == [False, False, True]
    assert len(telegrams) == 1


async def test_revival_needs_a_listed_unused_concept(db, monkeypatch):
    """Spec 0013, review round 1 H-1: a coherence-rejected video comes back only with a listed
    concept, in an allowed area, that no other video uses; a channel without a list is unchanged."""
    from scheduler import main as scheduler

    mp = await db.channel("mind_patterns")
    dl = await db.channel("delta_ledger")

    async def rejected(ch, anchor):
        vid = await db.video(ch, VideoState.REJECTED, assets_manifest={"scenes": []}, created_at=NOW,
                             concept_anchor=anchor)
        async with db.factory() as s:
            s.add(StateTransition(id=uuid.uuid4(), video_id=vid, from_state=VideoState.ASSEMBLED,
                                  to_state=VideoState.REJECTED,
                                  reason="quality_gate: edit_coherence failed (x)", created_at=NOW))
            await s.commit()
        return vid

    taken = await rejected(mp, "Loss aversion")
    free_text = await rejected(mp, "Learned helplessness in depression")
    await db.video(mp, VideoState.PENDING_REVIEW, concept_anchor="Loss Aversion", created_at=NOW)  # a newer video took it
    other = await rejected(dl, "anything at all")
    monkeypatch.setattr(scheduler, "get_session", db.session)
    monkeypatch.setattr(settings, "coherence_revive_created_after", "2026-01-01")
    monkeypatch.setattr(settings, "waiting_review_limit", 5)
    monkeypatch.setattr(scheduler, "COHERENCE_REVIVE_PER_TICK", 5)

    async def no_idea_job(_queue):
        return 0

    async def fake_enqueue(function_name, *args, queue_name=None, **kwargs):
        db.enqueued.append((function_name, args, queue_name))

    monkeypatch.setattr(scheduler, "queue_depth", no_idea_job)
    monkeypatch.setattr(scheduler, "enqueue", fake_enqueue)
    await scheduler.revive_coherence_rejects(None)
    assert (await db.get(taken)).state == VideoState.REJECTED
    assert (await db.get(free_text)).state == VideoState.REJECTED
    assert (await db.get(other)).state == VideoState.ORIGINALITY_PASSED  # no list: as before

    unused = await rejected(mp, "Grit")
    await scheduler.revive_coherence_rejects(None)
    assert (await db.get(unused)).state == VideoState.ORIGINALITY_PASSED


async def test_refused_revivals_never_starve_the_rest(db, monkeypatch):
    """Review round 2, M-1: with the real per-tick limit (2), two old ineligible rejects are
    marked once and never picked again, so the next eligible one is revived."""
    from scheduler import main as scheduler

    mp = await db.channel("mind_patterns")
    ids = []
    for age, anchor in ((3, "Learned helplessness in depression"), (2, "free text"), (1, "Grit")):
        vid = await db.video(mp, VideoState.REJECTED, assets_manifest={"scenes": []}, created_at=NOW,
                             concept_anchor=anchor)
        async with db.factory() as s:
            v = await s.get(Video, vid)
            v.updated_at = NOW - timedelta(days=age)  # oldest first
            s.add(StateTransition(id=uuid.uuid4(), video_id=vid, from_state=VideoState.ASSEMBLED,
                                  to_state=VideoState.REJECTED,
                                  reason="quality_gate: edit_coherence failed (x)", created_at=NOW))
            await s.commit()
        ids.append(vid)
    monkeypatch.setattr(scheduler, "get_session", db.session)
    monkeypatch.setattr(settings, "coherence_revive_created_after", "2026-01-01")
    assert scheduler.COHERENCE_REVIVE_PER_TICK == 2

    async def no_idea_job(_queue):
        return 0

    async def fake_enqueue(function_name, *args, queue_name=None, **kwargs):
        db.enqueued.append((function_name, args, queue_name))

    monkeypatch.setattr(scheduler, "queue_depth", no_idea_job)
    monkeypatch.setattr(scheduler, "enqueue", fake_enqueue)
    await scheduler.revive_coherence_rejects(None)  # the two oldest are refused and marked
    await scheduler.revive_coherence_rejects(None)  # ...so the next one is reached
    states = [(await db.get(v)).state for v in ids]
    assert states == [VideoState.REJECTED, VideoState.REJECTED, VideoState.ORIGINALITY_PASSED]
    async with db.factory() as s:
        from sqlalchemy import select as sa_select

        reasons = (await s.execute(sa_select(StateTransition.reason).where(
            StateTransition.reason.like(f"{scheduler.REVIVAL_REFUSED}%")))).scalars().all()
    assert len(reasons) == 2  # marked once each, not every tick


# --- spec 0015, AC-9: production follows the publishing calendar -------------------------------


async def _scheduled(db, ch, n, publish_at):
    for i in range(n):
        await db.video(ch, VideoState.UPLOADED, youtube_video_id=f"yt{i}", scheduled_publish_at=publish_at)


async def test_scheduled_ahead_holds_a_calendar_channel(db, caplog):
    ch = await db.channel("mind_patterns")  # has config/channels/mind_patterns/calendar.yaml
    await _scheduled(db, ch, 2, NOW + timedelta(days=2))
    await db.video(ch, VideoState.UPLOADED, youtube_video_id="past", scheduled_publish_at=NOW - timedelta(hours=1))
    assert await trigger(ch) == 1  # 2 ahead (an already-public one does not count)
    db.enqueued.clear()
    await _scheduled(db, ch, 1, NOW + timedelta(days=4))
    with caplog.at_level(logging.INFO, logger="shared.queue"):
        assert await trigger(ch) == 0  # 3 ahead
    assert "scheduled ahead: 3 long-form videos not yet public, limit 3" in caplog.text
    assert await trigger(ch, now=NOW + timedelta(days=3)) == 1  # two went public: room again


async def test_channel_without_calendar_not_held_by_schedule(db, delta_ledger_without_calendar):
    ch = await db.channel("delta_ledger")  # no calendar.yaml
    await _scheduled(db, ch, 5, NOW + timedelta(days=2))
    assert await trigger(ch) == 1
