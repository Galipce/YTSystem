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
import threading
import wave
import io

import pytest

from shared import nvidia_tts
from shared.nvidia_tts import AUDIO_EXT, NvidiaTTS, _to_wav
from services.asset_gen import generator


@pytest.fixture(autouse=True)
def _stub_riva():
    """riva is installed only in the asset_gen image, not the test env."""
    import sys
    import types

    if "riva" not in sys.modules:
        fake = types.ModuleType("riva")
        fake.client = types.SimpleNamespace(
            AudioEncoding=types.SimpleNamespace(LINEAR_PCM=1)
        )
        sys.modules["riva"] = fake
        sys.modules["riva.client"] = fake.client
    yield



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


# ── what went wrong live on 2026-09-07 ────────────────────────────────────

def test_the_chunk_cap_leaves_room_for_magpie_normalisation():
    """Magpie's limit is 400, but it measures the text after its own
    normalisation rather than the string we send.

    Chunks capped at exactly 400 came back as "Input sentence is longer
    than maximum sequence length: 406 > 400" - fourteen times, each a
    failed scene. Normalisation expands numbers and currency into words,
    so the overhead scales with the line's content and a cap set at the
    server's own number can never hold.
    """
    from shared.nvidia_tts import MAX_CHARS

    assert MAX_CHARS <= 360, "no headroom for normalisation expansion"


def test_a_transport_failure_is_reraised_as_a_plain_error():
    """grpc's errors carry a live channel, which holds an RLock.

    One propagating out of the job made arq die on "cannot pickle
    '_thread.RLock' object" while serialising the result - so the real
    cause never reached the job record, only the serialisation error
    did."""
    import pickle

    import shared.nvidia_tts as nvidia_tts

    class _Unpicklable(Exception):
        def __init__(self):
            super().__init__("triton exploded")
            self.lock = threading.RLock()      # what grpc's error holds

    class _Service:
        def synthesize(self, **kwargs):
            raise _Unpicklable()

    tts = nvidia_tts.NvidiaTTS.__new__(nvidia_tts.NvidiaTTS)
    tts._service = _Service()

    with pytest.raises(Exception) as caught:
        tts._synthesize_blocking("a line of narration", "Magpie-Multilingual.EN-US.Sofia")

    assert "triton exploded" in str(caught.value), "the real cause survives"
    pickle.dumps(caught.value)                  # the whole point


def test_a_piece_the_server_calls_too_long_is_split_and_retried():
    """Magpie measures its own units, not characters.

    Chunks capped at 305 characters were still rejected with
    "406 > 400" - the same 406 each time - so the ratio moves with what
    the line contains and no character cap can predict it. The server
    already tells us when a piece is too long; the fix is to act on that
    rather than guess a smaller constant.
    """
    import types

    import shared.nvidia_tts as nvidia_tts

    seen = []

    class _Service:
        def synthesize(self, text, **kwargs):
            seen.append(text)
            if len(text.split()) > 2:
                raise RuntimeError(
                    "Triton model failed: Input sentence is longer than "
                    "maximum sequence length: 406 > 400"
                )
            return types.SimpleNamespace(audio=b"pcm")

    tts = nvidia_tts.NvidiaTTS.__new__(nvidia_tts.NvidiaTTS)
    tts._service = _Service()

    audio = tts._synthesize_piece("one two three four five six", "voice")

    assert seen[0] == "one two three four five six", "the whole piece is tried first"

    accepted = [t for t in seen if len(t.split()) <= 2]
    assert " ".join(accepted) == "one two three four five six", (
        "the accepted pieces reconstruct the line, in order and with nothing lost"
    )
    assert audio == b"pcm" * len(accepted), "each one contributes its audio"


def test_splitting_gives_up_instead_of_looping_on_a_single_word():
    """A word that cannot be split must surface the real error, not
    recurse forever."""
    import types

    import shared.nvidia_tts as nvidia_tts

    class _Service:
        def synthesize(self, text, **kwargs):
            raise RuntimeError("Input sentence is longer than maximum sequence length: 406 > 400")

    tts = nvidia_tts.NvidiaTTS.__new__(nvidia_tts.NvidiaTTS)
    tts._service = _Service()

    with pytest.raises(RuntimeError) as caught:
        tts._synthesize_piece("supercalifragilistic", "voice")

    assert "NVIDIA TTS failed" in str(caught.value)
    assert "406 > 400" in str(caught.value), "the server's own reason survives"


def test_an_unrelated_failure_is_not_split_but_raised():
    """Splitting is a response to one specific signal. Any other failure
    must surface immediately rather than being retried four times."""
    import types

    import shared.nvidia_tts as nvidia_tts

    calls = []

    class _Service:
        def synthesize(self, text, **kwargs):
            calls.append(text)
            raise RuntimeError("UNAVAILABLE: connection refused")

    tts = nvidia_tts.NvidiaTTS.__new__(nvidia_tts.NvidiaTTS)
    tts._service = _Service()

    with pytest.raises(RuntimeError, match="connection refused"):
        tts._synthesize_piece("one two three four", "voice")

    assert len(calls) == 1, "no split attempts for an unrelated error"


def test_halve_splits_on_a_word_boundary():
    from shared.nvidia_tts import _halve

    assert _halve("one two three four") == ["one two", "three four"]
    assert _halve("single") == []
    assert _halve("") == []
