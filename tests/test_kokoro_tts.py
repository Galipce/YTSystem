"""Spec 0004 — narration on the self-hosted Kokoro voice (AC-1 to AC-5).

No network: the kokoro service is an httpx MockTransport, and the old
providers (Magpie on build.nvidia.com, ElevenLabs) are tripwires.
"""

import json
from types import SimpleNamespace

import httpx
import pytest

from services.asset_gen import generator
from shared import kokoro_tts
from shared.config import settings

WAV = b"RIFF\x00\x00\x00\x00WAVEfmt "


class Kokoro:
    """Fake kokoro service: records every speech request."""

    def __init__(self, status=200):
        self.status = status
        self.requests: list[dict] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/audio/speech":
            self.requests.append(json.loads(request.content))
            if self.status != 200:
                return httpx.Response(self.status, text="model error")
            return httpx.Response(200, content=WAV)
        return httpx.Response(404)


@pytest.fixture
def kokoro(monkeypatch):
    """TTS_PROVIDER=kokoro, with NVIDIA and ElevenLabs keys still present."""
    service = Kokoro()
    monkeypatch.setattr(settings, "tts_provider", "kokoro")
    monkeypatch.setattr(settings, "nvidia_api_key", "nvapi-test")
    monkeypatch.setattr(settings, "elevenlabs_api_key", "el-test")
    monkeypatch.setattr(kokoro_tts.KokoroTTS, "default_transport", httpx.MockTransport(service))

    def tripwire(*args, **kwargs):
        raise AssertionError("a narration provider other than Kokoro was used")

    monkeypatch.setattr(generator.nvidia_tts, "NvidiaTTS", tripwire)
    monkeypatch.setattr(generator, "TTSClient", tripwire)

    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(generator.asyncio, "sleep", no_sleep)
    return service


def channel(voice="am_michael", slug="mind_patterns"):
    return SimpleNamespace(slug=slug, tts_voice_id=voice)


async def test_kokoro_speaks_every_line_in_the_channel_voice(kokoro, tmp_path):
    tts, ext = generator._narration_tts(channel())
    assert isinstance(tts, kokoro_tts.KokoroTTS) and ext == "wav"

    lines = ["First scene line.", "Second scene line.", "And the closing call to action."]
    for i, line in enumerate(lines):
        audio = await generator._synthesize_cached(tts, line, "am_michael", tmp_path / f"scene_{i}.{ext}")
        assert audio == WAV

    assert [r["input"] for r in kokoro.requests] == lines
    assert {r["voice"] for r in kokoro.requests} == {"am_michael"}
    assert {r["model"] for r in kokoro.requests} == {"kokoro"}
    assert {r["response_format"] for r in kokoro.requests} == {"wav"}


async def test_channel_without_voice_fails_before_kokoro(kokoro):
    for empty in (None, "", "  "):
        with pytest.raises(kokoro_tts.MissingVoice, match="delta_ledger"):
            generator._narration_tts(channel(voice=empty, slug="delta_ledger"))
    assert kokoro.requests == []


async def test_kokoro_failing_three_times_fails_the_step(kokoro, tmp_path):
    kokoro.status = 500
    tts, ext = generator._narration_tts(channel())
    with pytest.raises(kokoro_tts.KokoroUnavailable):
        await generator._synthesize_cached(tts, "A line.", "am_michael", tmp_path / f"scene_0.{ext}")
    assert len(kokoro.requests) == 3
    assert not (tmp_path / f"scene_0.{ext}").exists()


async def test_a_long_line_goes_whole_in_one_request(kokoro, tmp_path):
    long_line = " ".join(f"Sentence number {n} keeps the narration going for a while." for n in range(60))
    assert len(long_line) > 3000
    tts, ext = generator._narration_tts(channel())
    await generator._synthesize_cached(tts, long_line, "am_michael", tmp_path / f"scene_0.{ext}")
    assert len(kokoro.requests) == 1
    assert kokoro.requests[0]["input"] == long_line


async def test_cache_reuse_and_respeak_on_change(kokoro, tmp_path):
    tts, ext = generator._narration_tts(channel())
    path = tmp_path / f"scene_0.{ext}"

    await generator._synthesize_cached(tts, "Same line.", "am_michael", path)
    await generator._synthesize_cached(tts, "Same line.", "am_michael", path)
    assert len(kokoro.requests) == 1  # unchanged line, voice and provider: reused

    await generator._synthesize_cached(tts, "Edited line.", "am_michael", path)
    assert len(kokoro.requests) == 2  # text changed
    await generator._synthesize_cached(tts, "Edited line.", "bf_emma", path)
    assert len(kokoro.requests) == 3  # voice changed

    # Audio another provider left for the same line and voice id is not reused.
    other = tmp_path / f"scene_1.{ext}"
    other.write_bytes(b"old magpie audio")
    other.with_suffix(".txt").write_text("am_michael\nOld provider line.", encoding="utf-8")
    assert await generator._synthesize_cached(tts, "Old provider line.", "am_michael", other) == WAV
    assert len(kokoro.requests) == 4


def test_streaming_wav_header_gets_its_real_sizes():
    # Kokoro-FastAPI v0.10.0 answers with RIFF/data sizes of 0xFFFFFFFF (seen
    # live 2026-12-07); the assembler times scenes from the file, so the
    # adapter must hand back a header that matches the audio.
    import io
    import struct
    import wave

    pcm = b"\x01\x00" * 24000  # 1 s of 16-bit mono at 24 kHz
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(pcm)
    streamed = bytearray(buf.getvalue())
    streamed[4:8] = b"\xff\xff\xff\xff"
    data_at = bytes(streamed).find(b"data")
    streamed[data_at + 4:data_at + 8] = b"\xff\xff\xff\xff"

    fixed = kokoro_tts.fix_wav_sizes(bytes(streamed))
    assert struct.unpack("<I", fixed[4:8])[0] == len(fixed) - 8
    with wave.open(io.BytesIO(fixed)) as w:
        assert w.getnframes() / w.getframerate() == 1.0
    assert fixed[data_at + 8:] == pcm  # audio untouched
    assert kokoro_tts.fix_wav_sizes(b"not a wav") == b"not a wav"


async def test_a_targeted_repair_never_keeps_another_voice(kokoro, tmp_path):
    # Review round 1, M-1: scenes a targeted repair keeps were built earlier,
    # possibly by Magpie or in another Kokoro voice. Their audio is re-checked,
    # so the repaired video is narrated by Kokoro in today's voice throughout.
    tts, ext = generator._narration_tts(channel())
    old = tmp_path / "scene_0.wav"
    old.write_bytes(b"magpie audio")
    old.with_suffix(".txt").write_text("Magpie-Multilingual.EN-US.Jason\nKept line.", encoding="utf-8")
    prior = {"narration": "Kept line.", "visual": "scene_0.jpg", "audio": "scene_0.wav", "source": "pixabay_image"}

    kept = await generator._keep_scene(tts, prior, 0, "am_michael", tmp_path, ext)
    assert kept["audio"] == "scene_0.wav" and kept["visual"] == "scene_0.jpg"
    assert old.read_bytes() == WAV  # spoken again by Kokoro
    assert [r["voice"] for r in kokoro.requests] == ["am_michael"]

    again = await generator._keep_scene(tts, prior, 0, "am_michael", tmp_path, ext)
    assert again == kept and len(kokoro.requests) == 1  # same voice: reused, no cost

    import inspect

    source = inspect.getsource(generator.run_asset_gen)
    # every kept scene passes through _keep_scene before it is appended
    assert "prior_scenes[i] = await _keep_scene(tts, prior_scenes[i], i, voice_id, video_dir, audio_ext)" in source
    keep_at = source.index("prior_scenes[i] = await _keep_scene(")
    assert source.index("scene_manifest.append(prior_scenes[i])") > keep_at


def test_narration_clients_are_built_only_in_narration_tts():
    # Review round 1, L-5 (and L-1, L-3): the AC-1 tests call the helpers
    # directly, so guard the source - a narration client built anywhere but
    # _narration_tts would bypass TTS_PROVIDER, and the voice check must come
    # before the breakdown's LLM call in both entry points.
    import ast
    import inspect

    tree = ast.parse(inspect.getsource(generator))
    builders = {"NvidiaTTS", "TTSClient", "KokoroTTS"}
    for func in (n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
        for call in (n for n in ast.walk(func) if isinstance(n, ast.Call)):
            name = getattr(call.func, "attr", getattr(call.func, "id", None))
            if name in builders:
                assert func.name == "_narration_tts", f"{name}() built in {func.name}, outside _narration_tts"

    for entry in (generator.run_asset_gen, generator.backfill_shorts):
        source = inspect.getsource(entry)
        assert "_narration_tts(channel)" in source, entry.__name__
        assert source.index("_narration_tts(channel)") < source.index("generate_json("), (
            f"{entry.__name__}: check the voice before the LLM call"
        )
        for call in (n for n in ast.walk(ast.parse(source.lstrip())) if isinstance(n, ast.Call)):
            if getattr(call.func, "id", None) == "_synthesize_cached":
                assert getattr(call.args[0], "id", None) == "tts", entry.__name__
                assert getattr(call.args[2], "id", None) == "voice_id", entry.__name__


def test_wav_fix_walks_chunks():
    # Review round 1, L-4: a LIST chunk whose payload contains "data" before
    # the samples, and a chunk after them, must not confuse the fix.
    import struct

    def chunk(cid: bytes, payload: bytes) -> bytes:
        return cid + struct.pack("<I", len(payload)) + payload + (b"\x00" if len(payload) & 1 else b"")

    fmt = chunk(b"fmt ", struct.pack("<HHIIHH", 1, 1, 24000, 48000, 2, 16))
    info = chunk(b"LIST", b"INFOdata in a tag")
    pcm = b"\x02\x00" * 2400
    tail = chunk(b"id3 ", b"tag")
    body = b"WAVE" + fmt + info + b"data" + b"\xff\xff\xff\xff" + pcm
    streamed = b"RIFF" + b"\xff\xff\xff\xff" + body
    fixed = kokoro_tts.fix_wav_sizes(streamed)
    data_at = 12 + len(fmt) + len(info)
    assert fixed[:data_at] == b"RIFF" + struct.pack("<I", len(streamed) - 8) + streamed[8:data_at]
    assert struct.unpack("<I", fixed[data_at + 4:data_at + 8])[0] == len(pcm)

    good = b"RIFF" + struct.pack("<I", 4 + len(fmt) + 8 + len(pcm) + len(tail)) + b"WAVE" + fmt \
        + b"data" + struct.pack("<I", len(pcm)) + pcm + tail
    assert kokoro_tts.fix_wav_sizes(good) == good  # a correct header (with a trailing chunk) is kept
