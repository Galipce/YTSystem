"""Spec 0004 — voice samples and channel voices (AC-2 duplicate check, AC-7).

The sample command never touches the database; the kokoro service is an
httpx MockTransport.
"""

from types import SimpleNamespace

import httpx
import pytest

from scripts import bootstrap_channels, kokoro_samples
from shared import kokoro_tts
from shared.config import settings

VOICES = ["af_heart", "am_michael", "bf_emma", "bm_george", "jf_alpha", "zf_xiaobei", "ef_dora",
          "af_jadzia", "am_price_inno", "bm_v0george"]  # last three: listed by the service, not official


def service(voices=VOICES):
    spoken = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/audio/voices":
            return httpx.Response(200, json={"voices": [{"id": v} for v in voices]})
        if request.url.path == "/v1/audio/speech":
            spoken.append(request.read().decode())
            return httpx.Response(200, content=b"RIFFwav")
        return httpx.Response(404)

    return httpx.MockTransport(handler), spoken


async def test_samples_per_english_voice(tmp_path, monkeypatch):
    transport, spoken = service()
    monkeypatch.setattr(kokoro_tts.KokoroTTS, "default_transport", transport)
    code = await kokoro_samples.main(["--out", str(tmp_path)])
    assert code == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "af_heart.wav", "am_michael.wav", "bf_emma.wav", "bm_george.wav",
    ]
    assert all(kokoro_samples.SAMPLE_TEXT in s for s in spoken)


async def test_unknown_voice_and_unreachable_service(tmp_path, monkeypatch, capsys):
    transport, spoken = service()
    monkeypatch.setattr(kokoro_tts.KokoroTTS, "default_transport", transport)
    assert await kokoro_samples.main(["--out", str(tmp_path), "--voice", "am_nobody"]) == 1
    out = capsys.readouterr().out
    assert "am_nobody" in out and "am_michael" in out and "bf_emma" in out
    assert list(tmp_path.iterdir()) == [] and spoken == []

    def down(request):
        raise httpx.ConnectError("connection refused", request=request)

    monkeypatch.setattr(kokoro_tts.KokoroTTS, "default_transport", httpx.MockTransport(down))
    assert await kokoro_samples.main(["--out", str(tmp_path)]) == 1
    assert "unreachable" in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []


def test_channel_setup_carries_its_voice(monkeypatch):
    monkeypatch.setattr(settings, "tts_provider", "kokoro")
    monkeypatch.setattr(bootstrap_channels, "KOKORO_VOICES", {"mind_patterns": "am_michael", "delta_ledger": "bf_emma"})
    mind = SimpleNamespace(tts_voice_id="SAz9YHcvj6GT2YYXdXww")
    bootstrap_channels.apply_voice(mind, "mind_patterns")
    assert mind.tts_voice_id == "am_michael"

    unset = SimpleNamespace(tts_voice_id=None)
    monkeypatch.setattr(bootstrap_channels, "KOKORO_VOICES", {"mind_patterns": None, "delta_ledger": "bf_emma"})
    bootstrap_channels.apply_voice(unset, "mind_patterns")
    assert unset.tts_voice_id is None  # not chosen yet: narration will refuse (AC-2)


def test_two_channels_cannot_share_a_voice():
    with pytest.raises(ValueError, match="am_michael"):
        bootstrap_channels.check_kokoro_voices({"mind_patterns": "am_michael", "delta_ledger": "am_michael"})
    assert bootstrap_channels.check_kokoro_voices({"mind_patterns": "am_michael", "delta_ledger": None}) is None


def test_unofficial_voices_are_never_assigned():
    # Review round 1, L-2: licence of the unofficial voices is not established.
    for voice in ("af_jadzia", "am_price_inno", "bm_v0george"):
        with pytest.raises(ValueError, match="official"):
            bootstrap_channels.check_kokoro_voices({"mind_patterns": voice, "delta_ledger": None})
    bootstrap_channels.check_kokoro_voices(bootstrap_channels.KOKORO_VOICES)  # the owner's choice is valid


async def test_an_unreadable_voice_list_writes_nothing(tmp_path, monkeypatch, capsys):
    # Review round 1, I-1.
    monkeypatch.setattr(
        kokoro_tts.KokoroTTS, "default_transport",
        httpx.MockTransport(lambda request: httpx.Response(200, text="<html>not json</html>")),
    )
    assert await kokoro_samples.main(["--out", str(tmp_path)]) == 1
    assert "unreachable" in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []


async def test_a_run_failing_halfway_writes_nothing(tmp_path, monkeypatch, capsys):
    # VERIFY round 1, gap 1 (AC-7): Kokoro answers the first voice, then fails;
    # no half-filled folder is left behind.
    answered = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/audio/voices":
            return httpx.Response(200, json={"voices": [{"id": v} for v in VOICES]})
        answered.append(request)
        if len(answered) == 1:
            return httpx.Response(200, content=b"RIFFwav")
        return httpx.Response(500, text="model error")

    monkeypatch.setattr(kokoro_tts.KokoroTTS, "default_transport", httpx.MockTransport(handler))
    assert await kokoro_samples.main(["--out", str(tmp_path)]) == 1
    assert len(answered) == 2
    assert "nothing written" in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []
