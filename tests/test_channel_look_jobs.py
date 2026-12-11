"""Spec 0019, AC-2 and AC-3 (VERIFY gap G-1) — the jobs pick the look of the video's own channel:
thumbnail_gen burns the channel's thumbnail system, the long-form render (run_assembler) and the
Short render (render_shorts_only) draw with the channel's on-screen style. tests/test_channel_look.py
proves the look functions given a look; this file proves which look each job hands them.

The DB, the LLM, Kie.ai and ffmpeg are faked (thumbnail_gen's harness is
tests/test_thumbnail_frame_fallback.py's)."""

import contextlib
import uuid
from io import BytesIO
from types import SimpleNamespace

import pytest
from PIL import Image

from services.assembler import renderer as R
from services.thumbnail_gen import generator as thumb
from services.thumbnail_gen.generator import BOTTOM_MARGIN, LEFT_MARGIN, THUMBNAIL_SIZE
from shared import look as L
from shared.config import settings
from shared.models import Channel, Video
from tests.test_thumbnail_frame_fallback import wired  # noqa: F401 - the fixture

SLUGS = ("mind_patterns", "delta_ledger")


def _rgb(hex_colour):
    h = hex_colour.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _close(a, b, tol=40):
    return all(abs(p - q) <= tol for p, q in zip(a, b))


# --- AC-2: thumbnail_gen ----------------------------------------------------------------------

@pytest.mark.parametrize("slug", SLUGS)
async def test_thumbnail_job_uses_the_videos_channel_look(wired, monkeypatch, slug):  # noqa: F811
    async def get_channel(session_, channel_id):
        return SimpleNamespace(slug=slug)

    monkeypatch.setattr(thumb, "get_channel", get_channel)
    monkeypatch.setattr(settings, "kie_api_key", "k")  # Kie answers: a plain green background
    assert await thumb.run_thumbnail_gen() == str(wired.video.id)

    image = Image.open(BytesIO((wired.dir / "thumbnail.jpg").read_bytes())).convert("RGB")
    w, h = THUMBNAIL_SIZE
    box = _rgb(L.load_look(slug).thumbnail.box)
    background = (0, 200, 0)
    top, bottom_left = image.getpixel((w // 2, 4)), image.getpixel((LEFT_MARGIN + 4, h - BOTTOM_MARGIN - 4))
    if L.load_look(slug).thumbnail.layout == "top_band":
        assert _close(top, box) and _close(bottom_left, background)
    else:
        assert _close(bottom_left, box) and _close(top, background)


# --- AC-3: the long-form and Short renders ----------------------------------------------------

def _video(slug_channel_id, **extra):
    return SimpleNamespace(id=uuid.uuid4(), channel_id=slug_channel_id, title="The Chip Glut", state="APPROVED",
                           shorts_video_path=None, shorts_segment="Nvidia sold every chip. Then it stopped.", **extra)


def _wire(monkeypatch, video, slug):
    class Session:
        async def get(self, model, key):
            if model is Channel:
                return SimpleNamespace(slug=slug)
            assert model is Video
            return video

        def add(self, row):
            pass

        async def commit(self):
            pass

    @contextlib.asynccontextmanager
    async def session():
        yield Session()

    monkeypatch.setattr(R, "get_session", session)


@pytest.mark.parametrize("slug", SLUGS)
async def test_short_render_uses_the_videos_channel_look(tmp_path, monkeypatch, slug):
    video = _video(uuid.uuid4(), assets_manifest={"shorts": {"scenes": [{"image": "a.png", "audio": "a.wav"}]}})
    _wire(monkeypatch, video, slug)
    seen = []

    async def fake_render(visual, audio, out, width, height, hook_text=None):
        seen.append(R._LOOK.get())

    async def nothing(*a, **k):
        return None

    monkeypatch.setattr(R, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(R, "_render_clip", fake_render)
    monkeypatch.setattr(R, "_concat", nothing)
    monkeypatch.setattr(R, "_normalize_loudness", nothing)
    R._LOOK.set(R.DEFAULT_VIDEO_LOOK if slug == "delta_ledger" else L.load_look("delta_ledger").video)
    assert await R.render_shorts_only(video.id) is True
    assert seen == [L.load_look(slug).video]


class _Stop(Exception):
    """Ends the long-form render at its first clip - the look is already in force there."""


@pytest.mark.parametrize("slug", SLUGS)
async def test_long_form_render_uses_the_videos_channel_look(tmp_path, monkeypatch, slug):
    scenes = [{"visual": "scene_0.png", "audio": "scene_0.wav", "source": "ai_generated", "narration": "x"}]
    video = _video(uuid.uuid4(), assets_manifest={"scenes": scenes})
    _wire(monkeypatch, video, slug)
    seen = []

    async def claim(session, *conditions, **kwargs):
        return video.id

    async def not_reusable(*a, **k):
        return False

    async def fake_render(visual, audio, out, width, height, hook_text=None):
        seen.append((R._LOOK.get(), hook_text))
        raise _Stop

    monkeypatch.setattr(R, "claim_oldest_video", claim)
    monkeypatch.setattr(R, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(R, "_clip_is_reusable", not_reusable)
    monkeypatch.setattr(R, "_render_clip", fake_render)
    R._LOOK.set(R.DEFAULT_VIDEO_LOOK if slug == "delta_ledger" else L.load_look("delta_ledger").video)
    with pytest.raises(_Stop):
        await R.run_assembler()
    assert seen == [(L.load_look(slug).video, "The Chip Glut")]


def test_the_two_channels_video_looks_differ():
    # Without this the two parametrized cases above could pass on one shared look.
    assert L.load_look("mind_patterns").video != L.load_look("delta_ledger").video
