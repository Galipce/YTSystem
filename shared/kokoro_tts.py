"""Kokoro-82M narration from the self-hosted `kokoro` service (spec 0004, ADR 0022).

Same contract as shared/nvidia_tts.py and shared/tts_client.py: text in,
audio bytes out. The service (Kokoro-FastAPI, pinned in docker-compose.yml)
speaks OpenAI's /v1/audio/speech and splits and stitches long input at
sentence boundaries itself, so one narration line is one request.

Kokoro voice ids (`am_michael`, `bf_emma`, ...) are not ElevenLabs or Magpie
ids: `channels.tts_voice_id` must hold a Kokoro id on this provider.
"""

import httpx

from shared.config import settings

AUDIO_EXT = "wav"
PROVIDER = "kokoro"
ENGLISH_PREFIXES = ("af_", "am_", "bf_", "bm_")  # American / British, female / male


class MissingVoice(RuntimeError):
    """The channel has no Kokoro voice chosen (spec 0004, requirement 2)."""


class KokoroUnavailable(RuntimeError):
    """The kokoro service could not be reached or did not answer with audio."""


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
        return reply.content

    async def voices(self) -> list[str]:
        try:
            async with self._client() as http:
                reply = await http.get("/v1/audio/voices")
                reply.raise_for_status()
        except httpx.HTTPError as exc:
            raise KokoroUnavailable(f"kokoro unreachable: {exc!r}") from exc
        listed = reply.json().get("voices", [])
        return sorted(v["id"] if isinstance(v, dict) else str(v) for v in listed)
