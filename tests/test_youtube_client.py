import json

import pytest

from shared.youtube_client import UPLOAD_BASE, YouTubeClient


@pytest.mark.asyncio
async def test_get_trending_videos_real_call():
    client = YouTubeClient()
    try:
        videos = await client.get_trending_videos(region_code="US", max_results=2)
    except Exception as exc:
        pytest.skip(f"YouTube API not reachable/configured in this environment: {exc}")
    assert isinstance(videos, list)


def test_upload_base_is_the_google_upload_endpoint():
    assert UPLOAD_BASE == "https://www.googleapis.com/upload/youtube/v3"


@pytest.mark.asyncio
async def test_get_my_channel_id_real_call_or_expected_no_channel_error():
    """Real channel ("Mind Patterns") exists as of 2026-07-26 - this
    either resolves it for real, or (e.g. a differently-scoped token in
    some other environment) hits the expected "no channel" error, never a
    silent failure."""
    client = YouTubeClient()
    try:
        channel_id = await client.get_my_channel_id()
        assert isinstance(channel_id, str) and channel_id
    except RuntimeError as exc:
        assert "No channel found" in str(exc)
    except Exception as exc:
        pytest.skip(f"YouTube API not reachable/configured in this environment: {exc}")


class _FakeResponse:
    def __init__(self, json_body=None, status_code=200, text=""):
        self._json = json_body or {}
        self.status_code = status_code
        self.text = text or json.dumps(self._json)

    def json(self):
        return self._json

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class _FakeAsyncClient:
    """Captures every call made through it so tests can assert on the
    exact request shape sent to Google's API, without a real network call."""

    calls = []

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, url, **kwargs):
        _FakeAsyncClient.calls.append(("GET", url, kwargs))
        return _FakeResponse(
            {"items": [{"brandingSettings": {"channel": {"title": "Mind Patterns"}, "image": {}}}]}
        )

    async def put(self, url, **kwargs):
        _FakeAsyncClient.calls.append(("PUT", url, kwargs))
        return _FakeResponse({})

    async def post(self, url, **kwargs):
        _FakeAsyncClient.calls.append(("POST", url, kwargs))
        return _FakeResponse({}, status_code=204)


@pytest.mark.asyncio
async def test_apply_channel_banner_merges_existing_branding_settings(monkeypatch):
    """Regression test: sending only {"image": ...} drops the existing
    brandingSettings.channel fields and Google rejects the whole request
    - found by a real 400 "Required" error against the live API."""
    _FakeAsyncClient.calls = []
    monkeypatch.setattr("shared.youtube_client.httpx.AsyncClient", _FakeAsyncClient)

    client = YouTubeClient.__new__(YouTubeClient)

    async def fake_token():
        return "fake-token"

    client._get_access_token = fake_token

    await client.apply_channel_banner("UC123", "https://example.com/banner.png")

    put_call = next(call for call in _FakeAsyncClient.calls if call[0] == "PUT")
    body = put_call[2]["json"]
    assert body["brandingSettings"]["channel"]["title"] == "Mind Patterns"
    assert body["brandingSettings"]["image"]["bannerExternalUrl"] == "https://example.com/banner.png"


@pytest.mark.asyncio
async def test_set_watermark_uses_numeric_positive_duration(monkeypatch):
    """Regression test: offsetMs/durationMs must be JSON numbers (a
    string value gets a vague 400 "Invalid Value"), and durationMs must
    be > 0 (0 is also rejected) - both found against the live API."""
    _FakeAsyncClient.calls = []
    monkeypatch.setattr("shared.youtube_client.httpx.AsyncClient", _FakeAsyncClient)

    client = YouTubeClient.__new__(YouTubeClient)

    async def fake_token():
        return "fake-token"

    client._get_access_token = fake_token

    await client.set_watermark("UC123", b"fake-image-bytes")

    post_call = next(call for call in _FakeAsyncClient.calls if call[0] == "POST")
    body_bytes = post_call[2]["content"]
    metadata_line = body_bytes.decode(errors="replace").split("\r\n\r\n")[1].split("\r\n--")[0]
    metadata = json.loads(metadata_line)
    assert isinstance(metadata["timing"]["offsetMs"], int)
    assert isinstance(metadata["timing"]["durationMs"], int)
    assert metadata["timing"]["durationMs"] > 0
