"""ElevenLabs TTS wrapper for script_gen's narration output (M2). Adapter
pattern per CLAUDE.md section 6 — voice/model choice lives in
config/models.yaml, callers never hit the ElevenLabs API directly.
"""

import httpx

from shared.config import settings

API_BASE = "https://api.elevenlabs.io/v1"
DEFAULT_MODEL = "eleven_flash_v2_5"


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
        resp.raise_for_status()
        return resp.content

    async def list_voices(self) -> list[dict]:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(f"{API_BASE}/voices", headers={"xi-api-key": self._api_key})
        resp.raise_for_status()
        return resp.json().get("voices", [])
