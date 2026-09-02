"""Narration is the one asset with no substitute, so its provider cannot
be a metered account that runs dry mid-run.

On 2026-09-02 ElevenLabs hit 0 credits with six Delta videos waiting and
asset_gen died on TTSQuotaExceeded for every one of them. NVIDIA hosts
Magpie TTS free on the same nvapi- key this repo already uses for text and
vision. Verified live against the real endpoint that day: three voices
synthesised a two-sentence line in 3.9-5.3s for ~10s of 44.1kHz mono
audio, RMS ~1200 across the file and the same mid-file - continuous
speech, not silence or a truncated clip.
"""

import inspect
import wave
import io

import pytest

from shared import nvidia_tts
from shared.nvidia_tts import AUDIO_EXT, NvidiaTTS, _to_wav
from services.asset_gen import generator


def test_pcm_is_wrapped_in_a_real_wav_container():
    """Riva returns raw PCM and there is no ffmpeg in the asset_gen image
    to transcode with, so the bytes have to carry their own header."""
    pcm = b"\x00\x01" * 44100

    data = _to_wav(pcm)

    with wave.open(io.BytesIO(data)) as w:
        assert w.getnchannels() == 1
        assert w.getsampwidth() == 2
        assert w.getframerate() == 44100
        assert w.getnframes() == 44100


def test_the_extension_matches_what_is_actually_written():
    """Writing WAV bytes into a .mp3 file would work - ffmpeg sniffs
    content - and would mislead everyone who looked at it later."""
    assert AUDIO_EXT == "wav"


def test_asset_gen_names_audio_from_the_provider():
    source = inspect.getsource(generator.run_asset_gen)

    assert 'f"scene_{i}.{audio_ext}"' in source
    assert 'f"scene_{i}.mp3"' not in source, "the extension must not be hardcoded"
    assert 'f"shorts_{i}.{audio_ext}"' in source
    assert 'f"cta.{audio_ext}"' in source


def test_nvidia_is_chosen_when_configured(monkeypatch):
    monkeypatch.setattr("shared.config.settings.nvidia_api_key", "nvapi-test")

    assert nvidia_tts.configured() is True


def test_elevenlabs_remains_the_path_without_a_key(monkeypatch):
    monkeypatch.setattr("shared.config.settings.nvidia_api_key", "")

    assert nvidia_tts.configured() is False


@pytest.mark.asyncio
async def test_a_magpie_voice_on_the_channel_wins_over_the_default(monkeypatch):
    """Channels store their own voice; an ElevenLabs id left in that
    column must not be sent to Riva as a voice name."""
    captured = {}

    def fake(self, text, voice):
        captured["voice"] = voice
        return b"audio"

    monkeypatch.setattr(NvidiaTTS, "_synthesize_blocking", fake)
    monkeypatch.setattr("shared.config.settings.nvidia_tts_voice", "Magpie-Multilingual.EN-US.Jason")
    tts = NvidiaTTS()

    await tts.synthesize("hello", "Magpie-Multilingual.EN-US.Aria")
    assert captured["voice"] == "Magpie-Multilingual.EN-US.Aria"

    await tts.synthesize("hello", "Ntx0GnBiEPjRS1PkJ0EA")   # an ElevenLabs id
    assert captured["voice"] == "Magpie-Multilingual.EN-US.Jason"


@pytest.mark.asyncio
async def test_an_empty_response_is_an_error_not_a_silent_file(monkeypatch):
    """A zero-byte scene would assemble into silence nobody notices until
    the video is watched.

    riva.client is stubbed rather than installed: it is a heavy gRPC
    dependency that only the container needs, and this test is about the
    empty-response branch, not the wire protocol."""
    import sys
    import types

    fake = types.ModuleType("riva.client")
    fake.AudioEncoding = types.SimpleNamespace(LINEAR_PCM=1)
    package = types.ModuleType("riva")
    package.client = fake
    monkeypatch.setitem(sys.modules, "riva", package)
    monkeypatch.setitem(sys.modules, "riva.client", fake)

    class _Empty:
        audio = b""

    tts = NvidiaTTS()
    tts._service = type("_S", (), {"synthesize": lambda self, **kw: _Empty()})()

    with pytest.raises(RuntimeError):
        await tts.synthesize("hello", "")
