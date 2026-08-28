"""Every ElevenLabs character is billed, and asset_gen re-runs a video from
scene 1 on every retry. A failure at scene 15 of 20 used to re-buy the
first 14 narrations, and a self_heal re-trigger re-bought all of them
again - which is how a deliberately topped-up account kept arriving back
at "quota_exceeded" (7 of 84158 credits left on 2026-08-28, with eight
videos looping through retries).
"""

import pytest

from services.asset_gen.generator import _synthesize_cached


class FakeTTS:
    """Counts what actually reaches the paid API."""

    def __init__(self):
        self.calls = []

    async def synthesize(self, text, voice_id, model_id=None):
        self.calls.append((voice_id, text))
        return f"audio::{voice_id}::{text}".encode()


@pytest.mark.asyncio
async def test_second_run_costs_nothing(tmp_path):
    tts = FakeTTS()
    path = tmp_path / "scene_0.mp3"

    first = await _synthesize_cached(tts, "the narration line", "voice-a", path)
    second = await _synthesize_cached(tts, "the narration line", "voice-a", path)

    assert first == second
    assert len(tts.calls) == 1, "the same line must not be bought twice"


@pytest.mark.asyncio
async def test_edited_narration_is_resynthesized(tmp_path):
    """Correctness beats thrift: a changed script must not ship old audio."""
    tts = FakeTTS()
    path = tmp_path / "scene_0.mp3"

    await _synthesize_cached(tts, "original line", "voice-a", path)
    result = await _synthesize_cached(tts, "rewritten line", "voice-a", path)

    assert len(tts.calls) == 2
    assert result == b"audio::voice-a::rewritten line"
    assert path.read_bytes() == result, "the file on disk must match the new line"


@pytest.mark.asyncio
async def test_changing_voice_resynthesizes(tmp_path):
    tts = FakeTTS()
    path = tmp_path / "scene_0.mp3"

    await _synthesize_cached(tts, "same line", "voice-a", path)
    await _synthesize_cached(tts, "same line", "voice-b", path)

    assert len(tts.calls) == 2, "a different voice is different audio"


@pytest.mark.asyncio
async def test_audio_without_its_sidecar_is_not_trusted(tmp_path):
    """A file left by an older run carries no proof of which line it is."""
    tts = FakeTTS()
    path = tmp_path / "scene_0.mp3"
    path.write_bytes(b"unknown audio from a previous version")

    result = await _synthesize_cached(tts, "the narration line", "voice-a", path)

    assert len(tts.calls) == 1
    assert result == b"audio::voice-a::the narration line"


@pytest.mark.asyncio
async def test_partial_run_only_pays_for_the_missing_scenes(tmp_path):
    """The real scenario: scenes 0-13 already done, job retried from 0."""
    tts = FakeTTS()
    lines = [f"narration for scene {i}" for i in range(20)]

    for i in range(14):  # first attempt got this far, then failed
        await _synthesize_cached(tts, lines[i], "voice-a", tmp_path / f"scene_{i}.mp3")
    assert len(tts.calls) == 14

    tts.calls.clear()
    for i in range(20):  # retry runs the whole video again
        await _synthesize_cached(tts, lines[i], "voice-a", tmp_path / f"scene_{i}.mp3")

    assert len(tts.calls) == 6, "only the six scenes never synthesized should be billed"
