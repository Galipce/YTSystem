"""A retry re-runs the whole video from scene 0. On the 94-scene video
rendered on 2026-08-29 that discarded 91 finished clips and started again
- three times - roughly 50 minutes of encoding thrown away each time,
which is also what kept six videos queued behind it.

Reuse has to be validated rather than assumed: a run killed mid-write
leaves a stub (clip_26.mp4 was 48 bytes after one such kill), and a
re-generated visual or re-synthesized narration makes an old clip wrong
rather than merely stale. Shipping the wrong scene is far worse than
re-encoding it.
"""

import os
import time

import pytest

from services.assembler.renderer import _clip_fingerprint, _clip_is_reusable

SCENE = {
    "source": "kie",
    "visual": "scene_0.jpg",
    "audio": "scene_0.mp3",
    "narration": "the line that was spoken",
}


def _setup(tmp_path, clip_bytes=b"x" * 4096, fingerprint=None, clip_newer=True):
    (tmp_path / SCENE["visual"]).write_bytes(b"v" * 128)
    (tmp_path / SCENE["audio"]).write_bytes(b"a" * 128)
    clip = tmp_path / "clip_0.mp4"
    clip.write_bytes(clip_bytes)
    if fingerprint is not None:
        clip.with_suffix(".src").write_text(fingerprint, encoding="utf-8")
    if clip_newer:
        future = time.time() + 10
        os.utime(clip, (future, future))
    return clip


@pytest.fixture
def playable(monkeypatch):
    async def ok(_path):
        return 3.0

    monkeypatch.setattr("services.assembler.renderer._ffprobe_duration", ok)


@pytest.mark.asyncio
async def test_intact_clip_from_the_same_scene_is_reused(tmp_path, playable):
    clip = _setup(tmp_path, fingerprint=_clip_fingerprint(SCENE))
    assert await _clip_is_reusable(clip, SCENE, tmp_path) is True


@pytest.mark.asyncio
async def test_truncated_clip_is_rejected(tmp_path, playable):
    """The 48-byte stub an interrupted run leaves behind."""
    clip = _setup(tmp_path, clip_bytes=b"x" * 48, fingerprint=_clip_fingerprint(SCENE))
    assert await _clip_is_reusable(clip, SCENE, tmp_path) is False


@pytest.mark.asyncio
async def test_clip_without_a_sidecar_is_not_trusted(tmp_path, playable):
    """Anything left by an older version carries no proof of its scene."""
    clip = _setup(tmp_path, fingerprint=None)
    assert await _clip_is_reusable(clip, SCENE, tmp_path) is False


@pytest.mark.asyncio
async def test_changed_narration_forces_a_rerender(tmp_path, playable):
    clip = _setup(tmp_path, fingerprint=_clip_fingerprint(SCENE))
    edited = {**SCENE, "narration": "a different line entirely"}
    assert await _clip_is_reusable(clip, edited, tmp_path) is False


@pytest.mark.asyncio
async def test_regenerated_visual_forces_a_rerender(tmp_path, playable):
    """asset_gen may replace the image after the clip was built - the clip
    is then wrong, not stale."""
    clip = _setup(tmp_path, fingerprint=_clip_fingerprint(SCENE), clip_newer=False)
    newer = time.time() + 60
    os.utime(tmp_path / SCENE["visual"], (newer, newer))
    assert await _clip_is_reusable(clip, SCENE, tmp_path) is False


@pytest.mark.asyncio
async def test_unplayable_clip_is_rejected(tmp_path, monkeypatch):
    async def boom(_path):
        raise RuntimeError("moov atom not found")

    monkeypatch.setattr("services.assembler.renderer._ffprobe_duration", boom)
    clip = _setup(tmp_path, fingerprint=_clip_fingerprint(SCENE))
    assert await _clip_is_reusable(clip, SCENE, tmp_path) is False


@pytest.mark.asyncio
async def test_missing_clip_is_rejected(tmp_path, playable):
    assert await _clip_is_reusable(tmp_path / "clip_0.mp4", SCENE, tmp_path) is False
