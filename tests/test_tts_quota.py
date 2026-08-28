"""ElevenLabs answers a drained account with HTTP 401, not 402 or 429.

raise_for_status() turns that into "Client error '401 Unauthorized'",
which reads as a bad API key - and on 2026-08-28 that is exactly how it
was read, for hours. The key was fine: short test calls succeeded because
a 4-character request still fit in the few credits left, while real
narration did not. The response body says which it is.
"""

import httpx
import pytest

from shared.tts_client import TTSClient, TTSQuotaExceeded

QUOTA_BODY = {
    "detail": {
        "type": "invalid_request",
        "code": "quota_exceeded",
        "message": "This request exceeds your quota of 84158. You have 7 credits remaining, "
        "while 10 credits are required for this request.",
    }
}


def _client(status, json_body=None, text=""):
    def handler(request):
        if json_body is not None:
            return httpx.Response(status, json=json_body)
        return httpx.Response(status, text=text)

    transport = httpx.MockTransport(handler)
    client = TTSClient(api_key="k")
    original = httpx.AsyncClient

    class Patched(original):
        def __init__(self, *a, **kw):
            kw["transport"] = transport
            super().__init__(*a, **kw)

    return client, Patched


@pytest.mark.asyncio
async def test_quota_exhaustion_is_named_not_reported_as_unauthorized(monkeypatch):
    client, patched = _client(401, QUOTA_BODY)
    monkeypatch.setattr(httpx, "AsyncClient", patched)

    with pytest.raises(TTSQuotaExceeded) as exc:
        await client.synthesize("some narration", voice_id="v1")

    message = str(exc.value)
    assert "credits" in message, "the operator must see it is a credits problem"
    assert "84158" in message, "the actual quota numbers belong in the error"


@pytest.mark.asyncio
async def test_a_genuine_auth_failure_still_raises_http_error(monkeypatch):
    """A real bad key must NOT be relabelled as a quota problem."""
    client, patched = _client(401, {"detail": {"code": "invalid_api_key", "message": "bad key"}})
    monkeypatch.setattr(httpx, "AsyncClient", patched)

    with pytest.raises(httpx.HTTPStatusError):
        await client.synthesize("some narration", voice_id="v1")


@pytest.mark.asyncio
async def test_success_returns_audio(monkeypatch):
    client, patched = _client(200, text="AUDIOBYTES")
    monkeypatch.setattr(httpx, "AsyncClient", patched)

    assert await client.synthesize("hi", voice_id="v1") == b"AUDIOBYTES"
