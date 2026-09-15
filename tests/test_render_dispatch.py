"""`-loop 1` on an .mp4 has taken this pipeline down three times.

asset_gen borrows a long-form visual whenever it cannot generate one,
and _borrowable_still falls back to an .mp4 clip when a video was
sourced entirely from footage. So a manifest entry called "image" is
quite often "scene_0.mp4". The still renderer puts `-loop 1` on its
input, ffmpeg answers "Option loop not found", and the exception takes
down the whole assemble_video job - discarding the long-form render
finished moments earlier in the same call.

Found on the long-form scene loop (257 failed assemblies over two days),
then in the Shorts backfill, then on the main Shorts path. The first two
were fixed by adding a branch at the call site; the third call site
still had the bug, and it stopped the pipeline for days while VidPulse
sat idle with nothing to analyse.

Dispatching inside _render_clip ends the class rather than the instance:
every caller, present and future, gets the renderer that matches the
file it actually has.
"""

import asyncio

import pytest

from services.assembler import renderer


@pytest.mark.asyncio
async def test_an_mp4_is_handed_to_the_video_renderer(tmp_path, monkeypatch):
    seen = {}

    async def fake_video_clip(video, audio, out, width, height, hook_text=None):
        seen["args"] = (video, audio, out, width, height, hook_text)

    async def explode(*args, **kwargs):
        raise AssertionError("ffmpeg must not be invoked for a video input here")

    monkeypatch.setattr(renderer, "_render_video_clip", fake_video_clip)
    monkeypatch.setattr(renderer, "_run", explode)

    visual = tmp_path / "scene_0.mp4"
    audio = tmp_path / "scene_0.wav"
    out = tmp_path / "clip_0.mp4"

    await renderer._render_clip(visual, audio, out, 1080, 1920, "HOOK")

    assert seen["args"] == (visual, audio, out, 1080, 1920, "HOOK"), (
        "every argument must be passed through unchanged"
    )


@pytest.mark.asyncio
async def test_an_image_still_takes_the_still_path(tmp_path, monkeypatch):
    """The dispatch must not swallow the normal case."""
    commands = []

    async def capture(cmd):
        commands.append(cmd)

    async def unexpected(*args, **kwargs):
        raise AssertionError("a still must not go to the video renderer")

    monkeypatch.setattr(renderer, "_run", capture)
    monkeypatch.setattr(renderer, "_render_video_clip", unexpected)
    monkeypatch.setattr(renderer, "_ffprobe_duration", lambda path: asyncio.sleep(0, result=3.0))

    await renderer._render_clip(
        tmp_path / "scene_0.jpg", tmp_path / "scene_0.wav", tmp_path / "clip_0.mp4", 1920, 1080
    )

    assert commands, "the still path builds an ffmpeg command"
    assert "-loop" in commands[0], "a still is looped, which is the whole point of this path"


@pytest.mark.asyncio
async def test_loop_never_reaches_an_mp4(tmp_path, monkeypatch):
    """The failure in its own words: ffmpeg rejects `-loop` on a video,
    so no command built for an .mp4 may carry it."""
    commands = []

    async def capture(cmd):
        commands.append(cmd)

    monkeypatch.setattr(renderer, "_run", capture)
    monkeypatch.setattr(renderer, "_ffprobe_duration", lambda path: asyncio.sleep(0, result=3.0))

    await renderer._render_clip(
        tmp_path / "scene_0.mp4", tmp_path / "scene_0.wav", tmp_path / "clip_0.mp4", 1080, 1920
    )

    for cmd in commands:
        assert "-loop" not in cmd, f"-loop applied to a video input: {cmd}"


def test_the_uppercase_extension_is_handled_too():
    """Borrowed names come from disk, and the check is a string compare."""
    import inspect

    source = inspect.getsource(renderer._render_clip)
    assert '.suffix.lower() == ".mp4"' in source
