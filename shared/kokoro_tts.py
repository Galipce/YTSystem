"""Kokoro-82M narration from the self-hosted `kokoro` service (spec 0004, ADR 0022).

Same contract as shared/nvidia_tts.py and shared/tts_client.py: text in,
audio bytes out. The service (Kokoro-FastAPI, pinned in docker-compose.yml)
speaks OpenAI's /v1/audio/speech and splits and stitches long input at
sentence boundaries itself, so one narration line is one request.

Kokoro voice ids (`am_michael`, `bf_emma`, ...) are not ElevenLabs or Magpie
ids: `channels.tts_voice_id` must hold a Kokoro id on this provider.
"""

import struct

import httpx

from shared.config import settings

AUDIO_EXT = "wav"
PROVIDER = "kokoro"
ENGLISH_PREFIXES = ("af_", "am_", "bf_", "bm_")  # American / British, female / male
# The American and British voices of Kokoro-82M's own VOICES.md (Apache-2.0,
# hexgrad/Kokoro-82M). The service also lists voices that are not there
# (`*_inno`, `af_jadzia`, `v0*`) whose licence for a monetised channel is not
# established - they are never offered nor assigned (review round 1, L-2).
OFFICIAL_VOICES = frozenset({
    "af_heart", "af_alloy", "af_aoede", "af_bella", "af_jessica", "af_kore", "af_nicole",
    "af_nova", "af_river", "af_sarah", "af_sky",
    "am_adam", "am_echo", "am_eric", "am_fenrir", "am_liam", "am_michael", "am_onyx",
    "am_puck", "am_santa",
    "bf_alice", "bf_emma", "bf_isabella", "bf_lily",
    "bm_daniel", "bm_fable", "bm_george", "bm_lewis",
})


class MissingVoice(RuntimeError):
    """The channel has no Kokoro voice chosen (spec 0004, requirement 2)."""


class KokoroUnavailable(RuntimeError):
    """The kokoro service could not be reached or did not answer with audio."""


def fix_wav_sizes(audio: bytes) -> bytes:
    """Kokoro-FastAPI writes a streaming WAV header: the RIFF and data sizes
    are 0xFFFFFFFF ("unknown"), so a 15 s line reads as ~50 hours to any tool
    that trusts the header. Seen live 2026-12-07 on v0.10.0. asset_gen and
    the assembler time scenes from these files (ffprobe), so the sizes are
    rewritten to the real ones; the audio itself is untouched."""
    if len(audio) < 12 or audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
        return audio
    # Walk the chunks rather than search for b"data": a LIST/INFO payload may
    # hold those bytes, and a chunk after the samples must not be counted as
    # audio (review round 1, L-4). Only an unknown or overlong data size is
    # rewritten - a correct header is returned as it is.
    at = 12
    while at + 8 <= len(audio):
        chunk_id = audio[at:at + 4]
        size = struct.unpack("<I", audio[at + 4:at + 8])[0]
        if chunk_id == b"data":
            available = len(audio) - at - 8
            if size <= available:
                return audio if struct.unpack("<I", audio[4:8])[0] == len(audio) - 8 else _riff_size(audio)
            fixed = bytearray(audio)
            fixed[at + 4:at + 8] = struct.pack("<I", available)
            return _riff_size(bytes(fixed))
        if size > len(audio) - at - 8:  # a broken non-data chunk: leave the file alone
            return audio
        at += 8 + size + (size & 1)
    return audio


def _riff_size(audio: bytes) -> bytes:
    fixed = bytearray(audio)
    fixed[4:8] = struct.pack("<I", len(audio) - 8)
    return bytes(fixed)


def require_voice(channel) -> str:
    voice = (getattr(channel, "tts_voice_id", None) or "").strip()
    if not voice:
        raise MissingVoice(
            f"channel {getattr(channel, 'slug', '?')!r} has no Kokoro voice (tts_voice_id) - pick one "
            "from the samples (scripts/kokoro_samples.py) and set it in scripts/bootstrap_channels.py"
        )
    return voice


class KokoroTTS:
    provider = PROVIDER  # part of asset_gen's audio-cache fingerprint (AC-5)
    default_transport: httpx.AsyncBaseTransport | None = None  # tests swap in a fake service

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None):
        self._transport = transport or self.default_transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=settings.kokoro_url.rstrip("/"),
            timeout=settings.kokoro_timeout_s,
            transport=self._transport,
        )

    async def synthesize(self, text: str, voice_id: str = "") -> bytes:
        if not voice_id:
            raise MissingVoice("no Kokoro voice given")
        body = {"model": "kokoro", "input": text, "voice": voice_id, "response_format": AUDIO_EXT, "speed": 1.0}
        try:
            async with self._client() as http:
                reply = await http.post("/v1/audio/speech", json=body)
        except httpx.HTTPError as exc:
            raise KokoroUnavailable(f"kokoro unreachable: {exc!r}") from exc
        if reply.status_code != 200 or not reply.content:
            raise KokoroUnavailable(f"kokoro answered {reply.status_code}: {reply.text[:200]}")
        return fix_wav_sizes(reply.content)

    async def voices(self) -> list[str]:
        try:
            async with self._client() as http:
                reply = await http.get("/v1/audio/voices")
                reply.raise_for_status()
        except httpx.HTTPError as exc:
            raise KokoroUnavailable(f"kokoro unreachable: {exc!r}") from exc
        try:
            listed = reply.json().get("voices", [])
            return sorted(v["id"] if isinstance(v, dict) else str(v) for v in listed)
        except (ValueError, AttributeError, KeyError, TypeError) as exc:  # review round 1, I-1
            raise KokoroUnavailable(f"kokoro answered an unreadable voice list: {exc!r}") from exc
