"""Spec 0014 — quality_gate checks a marked video's narrated length first, before any VidPulse
request: out of its channel's range → REJECTED and replaced, the history naming the length and
the range; an unmarked video (scripted before deploy) is never checked (AC-3, AC-10).
Real SQL on aiosqlite; VidPulse and the replacement trigger are faked."""

import contextlib
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from services.quality_gate import generator as QG
from shared import format_rules as F
from shared.models import Channel, StateTransition, Video, VideoState


class ReachedVidPulse(Exception):
    pass


class VidPulse:
    def __init__(self, *a, **k):
        pass

    async def analyze_video_file(self, *a, **k):
        raise ReachedVidPulse


@pytest.fixture
async def env(tmp_path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'qg.db'}")
    async with engine.begin() as conn:
        for table in (Channel.__table__, Video.__table__, StateTransition.__table__):
            await conn.run_sync(table.create)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    @contextlib.asynccontextmanager
    async def session():
        async with factory() as s:
            yield s

    class Env:
        pass

    e = Env()
    e.factory, e.replacements, e.video_id = factory, [], None

    async def claim(s, *conditions, **kwargs):
        return e.video_id

    async def fake_trigger(channel_id, now=None):
        e.replacements.append(channel_id)
        return 1

    async def coherence(*a, **k):
        return True, "skipped"

    monkeypatch.setattr(QG, "get_session", session)
    monkeypatch.setattr(QG, "claim_oldest_video", claim)
    monkeypatch.setattr(QG, "trigger_idea_gen_if_room", fake_trigger)
    monkeypatch.setattr(QG, "VidPulseClient", VidPulse)
    monkeypatch.setattr(QG, "_check_edit_coherence", coherence)
    monkeypatch.setattr(QG, "MEDIA_ROOT", tmp_path)

    async def add(slug, seconds, mark=F.MARK):
        async with factory() as s:
            ch = (await s.execute(select(Channel).where(Channel.slug == slug))).scalar_one_or_none()
            if ch is None:
                ch = Channel(id=uuid.uuid4(), slug=slug, name=slug, niche="n", status="active")
                s.add(ch)
            v = Video(id=uuid.uuid4(), channel=slug, channel_id=ch.id, niche="n", state=VideoState.ASSEMBLED,
                      title="t", format_rules=mark, narrated_seconds=seconds, video_path="v.mp4")
            s.add(v)
            await s.commit()
        (tmp_path / "v.mp4").write_bytes(b"0")
        e.video_id = v.id

    async def get():
        async with factory() as s:
            video = await s.get(Video, e.video_id)
            reasons = (await s.execute(select(StateTransition.reason))).scalars().all()
        return video, reasons

    e.add, e.get = add, get
    yield e
    await engine.dispose()


@pytest.mark.parametrize("slug, seconds, ok", [
    ("mind_patterns", 323, False), ("mind_patterns", 324, True),     # 5:23 / 5:24
    ("mind_patterns", 528, True), ("mind_patterns", 529, False),     # 8:48 / 8:49
    ("delta_ledger", 485, False), ("delta_ledger", 486, True),       # 8:05 / 8:06
    ("delta_ledger", 858, True), ("delta_ledger", 859, False),       # 14:18 / 14:19
])
async def test_narrated_length_bounds_both_channels(env, slug, seconds, ok):
    await env.add(slug, seconds)
    if ok:
        with pytest.raises(ReachedVidPulse):  # the length passed; the gate goes on to VidPulse
            await QG.run_quality_gate()
        video, reasons = await env.get()
        assert video.state == VideoState.ASSEMBLED and reasons == []
    else:
        result = await QG.run_quality_gate()
        assert result["passed"] is False
        video, [reason] = await env.get()
        assert video.state == VideoState.REJECTED
        lo, hi = F.load_format(slug).seconds_bounds
        assert F._mmss(seconds) in reason and f"{F._mmss(lo)}-{F._mmss(hi)}" in reason and "replaced" in reason
        assert env.replacements == [video.channel_id]


async def test_out_of_range_rejected_before_vidpulse(env):
    await env.add("mind_patterns", 600)  # 10:00 - VidPulse would raise if it were reached
    result = await QG.run_quality_gate()
    assert result == {"video_id": str(env.video_id), "passed": False,
                      "reason": "narrated length 10:00 is outside 5:24-8:48"}


async def test_unmarked_video_not_checked(env):
    """AC-10: a video scripted before deploy (no mark) goes on as before, even at 10:00."""
    await env.add("mind_patterns", 600, mark=None)
    with pytest.raises(ReachedVidPulse):
        await QG.run_quality_gate()
    video, reasons = await env.get()
    assert video.state == VideoState.ASSEMBLED and reasons == [] and env.replacements == []
