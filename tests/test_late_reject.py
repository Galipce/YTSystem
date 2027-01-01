"""Spec 0030 - an approved video can still be rejected until its upload starts, and a rejected one
is never uploaded (AC-10); the "Facts" section (AC-9). Real SQL on aiosqlite; YouTube is faked."""

import contextlib
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import dashboard.app.main as main
from services.uploader import generator as uploader
from shared import fact_check as FC
from shared.models import StateTransition, Video, VideoState
from tests.test_owner_note import _video
from tests.test_review_thumbnails import card


@pytest.fixture
async def env(tmp_path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'late.db'}")
    async with engine.begin() as conn:
        for table in (Video.__table__, StateTransition.__table__):
            await conn.run_sync(table.create)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    @contextlib.asynccontextmanager
    async def session():
        async with factory() as s:
            yield s

    e = SimpleNamespace(session=session, replaced=[], uploads=[], id=None)

    async def replace(channel_id):
        e.replaced.append(channel_id)

    class YouTube:
        def __init__(self, channel):
            pass

        async def upload_video(self, data, metadata):
            e.uploads.append(data)
            return "yt1"

        async def set_video_thumbnail(self, *a):
            pass

    async def channel(_session, _id):
        return SimpleNamespace(slug="none", youtube_playlist_id_all_episodes=None)

    async def slot(*_a):
        return datetime(2027, 1, 5, 12, tzinfo=timezone.utc)

    for name in ("v.mp4", "s.mp4", "t.jpg"):
        (tmp_path / name).write_bytes(name.encode())
    monkeypatch.setattr(main, "get_session", session)
    monkeypatch.setattr(main, "trigger_idea_gen_if_room", replace)
    monkeypatch.setattr(uploader, "get_session", session)
    monkeypatch.setattr(uploader, "YouTubeClient", YouTube)
    monkeypatch.setattr(uploader, "get_channel", channel)
    monkeypatch.setattr(uploader, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(uploader, "_next_publish_at", slot)
    monkeypatch.setattr(uploader, "_shorts_publish_at", slot)
    monkeypatch.setattr(uploader, "_upload_breaks", lambda *a: [])
    monkeypatch.setattr(uploader, "_build_metadata", lambda *a: {})
    monkeypatch.setattr(uploader, "_build_shorts_metadata", lambda *a: {})

    async def add(**extra):
        async with factory() as s:
            v = Video(id=uuid.uuid4(), channel="c", channel_id=uuid.uuid4(), niche="n", title="t", video_path="v.mp4",
                      shorts_video_path="s.mp4", thumbnail_path="t.jpg", **{"state": VideoState.APPROVED, **extra})
            s.add(v)
            await s.commit()
            e.id = v.id

    async def get():
        async with factory() as s:
            return await s.get(Video, e.id)

    async def reject(reason="wrong figure"):
        response = await main.reject_approved_video(str(e.id), reason=reason)
        return parse_qs(urlsplit(response.headers["location"]).query)

    async def reasons():
        async with factory() as s:
            return (await s.execute(select(StateTransition.reason))).scalars().all()

    e.add, e.get, e.reject, e.reasons = add, get, reject, reasons
    yield e
    await engine.dispose()


async def test_approved_can_be_rejected(env):
    await env.add()
    assert "msg" in await env.reject()
    video = await env.get()
    assert video.state == VideoState.REJECTED and env.replaced == [video.channel_id]
    assert "wrong figure" in (await env.reasons())[0]


@pytest.mark.parametrize("extra", [
    {"state": VideoState.UPLOADED, "youtube_video_id": "x"},
    {"shorts_youtube_video_id": "x"},
    {"claimed_at": datetime.now(timezone.utc)},
    {"state": VideoState.ORIGINALITY_PASSED},
])
async def test_uploaded_or_uploading_cannot(env, extra):
    await env.add(**extra)
    before = (await env.get()).state
    assert "error" in await env.reject()
    assert (await env.get()).state == before and env.replaced == [] and await env.reasons() == []


async def test_a_dead_upload_does_not_block_the_reject_for_ever(env):
    await env.add(claimed_at=datetime.now(timezone.utc) - timedelta(minutes=31))
    assert "msg" in await env.reject()


async def test_empty_reason_is_refused(env):
    await env.add()
    assert "sebebini" in (await env.reject("  "))["error"][0]
    assert (await env.get()).state == VideoState.APPROVED


@pytest.mark.parametrize("upload", ["upload_video_by_id", "upload_shorts_by_id"])
@pytest.mark.parametrize("state", [VideoState.REJECTED, VideoState.PENDING_REVIEW])
async def test_a_rejected_video_cannot_be_uploaded(env, upload, state):
    await env.add(state=state)
    with pytest.raises(uploader.UploadNotAllowed):
        await getattr(uploader, upload)(env.id)
    assert env.uploads == [] and (await env.get()).state == state


@pytest.mark.parametrize("upload, slot", [("upload_video_by_id", "_next_publish_at"),
                                          ("upload_shorts_by_id", "_shorts_publish_at")])
async def test_a_reject_during_the_preparation_stops_the_upload(env, monkeypatch, upload, slot):
    await env.add()

    async def rejected_now(*_a):
        await env.reject()
        return datetime(2027, 1, 5, 12, tzinfo=timezone.utc)

    monkeypatch.setattr(uploader, slot, rejected_now)
    with pytest.raises(uploader.UploadNotAllowed):
        await getattr(uploader, upload)(env.id)
    assert env.uploads == [] and (await env.get()).state == VideoState.REJECTED


async def test_an_approved_video_uploads_and_its_claim_ends(env):
    await env.add()
    await uploader.upload_video_by_id(env.id)
    await uploader.upload_shorts_by_id(env.id)
    video = await env.get()
    assert env.uploads == [b"v.mp4", b"s.mp4"]
    assert video.state == VideoState.UPLOADED and video.claimed_at is None


@pytest.mark.parametrize("upload", ["upload_video_by_id", "upload_shorts_by_id"])
async def test_a_failed_upload_can_be_rejected_at_once(env, monkeypatch, upload):
    await env.add()

    async def dead(self, data, metadata):
        assert (await env.get()).claimed_at is not None  # marked while it runs
        raise RuntimeError("invalid_grant")

    monkeypatch.setattr(uploader.YouTubeClient, "upload_video", dead)
    with pytest.raises(RuntimeError):
        await getattr(uploader, upload)(env.id)
    assert (await env.get()).claimed_at is None
    assert "msg" in await env.reject()


# --- the pages -------------------------------------------------------------------------------


def detail(**fields):
    video = Video(id=uuid.uuid4(), channel="c", niche="n", created_at=datetime(2026, 12, 31, tzinfo=timezone.utc),
                  **{"state": VideoState.APPROVED, "video_path": "v.mp4", "shorts_video_path": "s.mp4", **fields})
    return main.templates.env.get_template("video_detail.html").render(v=video, channel=None, msg=None, error=None, timeline=[])


@pytest.mark.parametrize("fields, upload, reject", [
    ({}, True, True),
    ({"state": VideoState.REJECTED}, False, False),
    ({"state": VideoState.PENDING_REVIEW}, False, False),
    ({"state": VideoState.UPLOADED, "youtube_video_id": "x"}, True, False),
    ({"state": VideoState.UPLOADED, "youtube_video_id": "x", "shorts_youtube_video_id": "y"}, False, False),
])
def test_the_buttons_follow_the_state(fields, upload, reject):
    html = detail(**fields)
    assert ("/upload-all" in html) is upload
    assert ('class="late-reject"' in html) is reject


def _facts(*claims, corrections=()):
    return {**FC.start(datetime.now(timezone.utc)), "status": FC.PASSED, "claims": list(claims),
            "corrections": list(corrections)}


def _claim(verdict, quote):
    return {"quote": quote, "claim": "c", "verdict": verdict, "correct": "", "publisher": "Meta",
            "url": "https://investor.example/q3" if verdict == "supported" else "", "date": "2026-10-21", "affected": []}


def test_the_card_shows_every_facts_state():
    assert "Denetlenmedi <span" in card(_video(fact_check=None))
    assert "Henüz denetlenmedi" in card(_video(fact_check=FC.start(datetime.now(timezone.utc))))

    html = card(_video(fact_check=_facts(_claim("supported", "Sales rose."))))
    assert "1 doğrulandı · 0 bulunamadı · 0 düzeltildi" in html and 'href="https://investor.example/q3"' in html

    html = card(_video(fact_check=_facts(_claim("not_found", "Nobody <b>knows</b>."))))
    assert "0 doğrulandı · 1 bulunamadı" in html and "Nobody &lt;b&gt;knows&lt;/b&gt;." in html

    fixed = {"old": "It was 115.", "new": "It was 135.", "url": "https://investor.example/q3", "publisher": "Meta"}
    html = card(_video(fact_check=_facts(corrections=[fixed])))
    assert "Eski: It was 115." in html and "Yeni: It was 135." in html and "Kaynak: <a href=" in html

    bad = {**_claim("supported", "x"), "url": "javascript:alert(1)"}
    assert "javascript:" not in card(_video(fact_check=_facts(bad)))
