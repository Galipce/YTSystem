"""Spec 0014 — the assembler: no like/subscribe popup in the first 30 seconds (it starts at 40%
of the video), the end-of-video one unchanged, and the Short's on-screen text from the first
frame is its first spoken sentence (AC-8, AC-9)."""

import contextlib
import inspect
import uuid
from types import SimpleNamespace

import pytest

from services.assembler import renderer as R


@pytest.mark.parametrize("total, start", [
    (240.0, 96.0),    # a 4:00 video: 1:36
    (210.0, 84.0),    # 3:30: 1:24
    (60.0, 30.0),     # 40% would be 0:24 - never before 0:30
    (75.0, 30.0),     # exactly 0:30
    (720.0, 288.0),   # a 12:00 Delta Ledger video: 4:48
])
def test_cta_starts_at_40_percent_never_before_30s(total, start):
    s, e = R.cta_intro_window(total)
    assert s == pytest.approx(start) and s >= 30.0
    assert e - s == pytest.approx(R.CTA_CLIP_DURATION)


def test_the_render_uses_the_window_and_the_end_cta_is_unchanged():
    source = inspect.getsource(R.run_assembler)
    assert "_overlay_cta(concat_path, intro_out, *cta_intro_window(total_duration))" in source
    # the end-of-video popup still ends with the video, running its own ~8 s
    assert "end_start = max(0.0, total_duration - min(CTA_CLIP_DURATION, cta_scene_duration))" in source
    assert "await _overlay_cta(intro_out, final_path_raw, end_start, total_duration)" in source
    assert R.CTA_CLIP_DURATION == pytest.approx(8.0)


def test_end_cta_unchanged():
    # The constant the end window reuses keeps the clip's own runtime.
    assert R.CTA_OVERLAY_END - R.CTA_OVERLAY_START == pytest.approx(8.0)


def test_shorts_text_helper():
    assert R.shorts_hook_text("You stayed because you paid. The rest explains it.", "Title") == "You stayed because you paid."
    assert R.shorts_hook_text(None, "The title") == "The title"
    assert R.shorts_hook_text("", None) == ""


async def test_shorts_text_is_the_first_sentence(tmp_path, monkeypatch):
    """The rendered Short's first clip carries the first spoken sentence as its on-screen text
    (shown from frame 0, renderer.HOOK_OVERLAY_SECONDS long); later clips carry none."""
    vid = uuid.uuid4()
    video = SimpleNamespace(
        id=vid, title="Sunk Cost Fallacy: Why You Stay", state="APPROVED", shorts_video_path=None,
        shorts_segment="You stayed because you already paid. That is the trap.",
        assets_manifest={"shorts": {"scenes": [{"image": "a.png", "audio": "a.wav"}, {"image": "b.png", "audio": "b.wav"}]}},
    )

    class Session:
        async def get(self, model, key):
            return video

        def add(self, row):
            pass

        async def commit(self):
            pass

    @contextlib.asynccontextmanager
    async def session():
        yield Session()

    hooks = []

    async def fake_render(visual, audio, out, width, height, hook_text=None):
        hooks.append(hook_text)

    async def nothing(*a, **k):
        return None

    monkeypatch.setattr(R, "get_session", session)
    monkeypatch.setattr(R, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(R, "_render_clip", fake_render)
    monkeypatch.setattr(R, "_concat", nothing)
    monkeypatch.setattr(R, "_normalize_loudness", nothing)
    assert await R.render_shorts_only(vid) is True
    assert hooks == ["You stayed because you already paid.", None]


def test_full_assembly_passes_the_same_text_to_the_first_shorts_clip():
    source = inspect.getsource(R.run_assembler)
    assert "hook_text=shorts_hook_text(shorts_segment, title) if i == 0 else None" in source
    assert "fresh_video.narrated_seconds = narrated_seconds" in source
