"""ElevenLabs TTS wrapper for script_gen's narration output (M2). Adapter
pattern per CLAUDE.md section 6 — voice/model choice lives in
config/models.yaml, callers never hit the ElevenLabs API directly.
"""

import httpx

from shared.config import settings

API_BASE = "https://api.elevenlabs.io/v1"
DEFAULT_MODEL = "eleven_flash_v2_5"


class TTSQuotaExceeded(RuntimeError):
    """Out of ElevenLabs credits. Distinct from a transient failure because
    nothing about retrying it can help - only topping up the account can."""


class TTSClient:
    def __init__(self, api_key: str | None = None):
        self._api_key = api_key or settings.elevenlabs_api_key

    async def synthesize(self, text: str, voice_id: str, model_id: str = DEFAULT_MODEL) -> bytes:
        async with httpx.AsyncClient(timeout=60) as client:
            resp = await client.post(
                f"{API_BASE}/text-to-speech/{voice_id}",
                headers={"xi-api-key": self._api_key},
                json={"text": text, "model_id": model_id},
            )
        if resp.status_code != 200:
            # raise_for_status() alone reports only "401 Unauthorized",
            # which is actively misleading here: ElevenLabs answers a
            # *quota exhaustion* with 401, not 402/429. On 2026-08-28 that
            # sent the investigation after the API key for hours - the key
            # was fine and short test calls succeeded, because a 4-character
            # request still fit in the handful of credits left, while real
            # narration did not. The body says exactly which it is, so
            # surface it.
            detail = ""
            try:
                detail = resp.json().get("detail", {}).get("message", "") or resp.text[:300]
            except ValueError:
                detail = resp.text[:300]
            if "quota_exceeded" in resp.text:
                raise TTSQuotaExceeded(f"ElevenLabs credits exhausted: {detail}")
            resp.raise_for_status()
        return resp.content

    async def list_voices(self) -> list[dict]:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(f"{API_BASE}/voices", headers={"xi-api-key": self._api_key})
        resp.raise_for_status()
        return resp.json().get("voices", [])
