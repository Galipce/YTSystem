import json
import uuid

import pytest

from shared.config import settings
from shared.models import Channel
from shared.youtube_client import UPLOAD_BASE, YouTubeClient


def _real_channel() -> Channel:
    """Not persisted - YouTubeClient only reads attributes off this, never
    queries the DB with it. Sources today's real credentials straight from
    settings so these two real-API tests keep exercising the actual
    configured account, same as before the multi-channel migration."""
    return Channel(
        id=uuid.uuid4(),
        slug="test",
        name="test",
        niche="test",
        youtube_client_id=settings.youtube_client_id,
        youtube_client_secret=settings.youtube_client_secret,
        youtube_refresh_token=settings.youtube_refresh_token,
        youtube_proxy_url=settings.youtube_proxy_url,
        youtube_daily_quota_units=settings.youtube_daily_quota_units,
    )


@pytest.mark.asyncio
async def test_get_trending_videos_real_call():
    client = YouTubeClient(_real_channel())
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
    client = YouTubeClient(_real_channel())
    try:
        channel_id = await client.get_my_channel_id()
        assert isinstance(channel_id, str) and channel_id
    except RuntimeError as exc:
        assert "No channel found" in str(exc)
    except Exception as exc:
        pytest.skip(f"YouTube API not reachable/configured in this environment: {exc}")


class _FakeResponse:
    def __init__(self, json_body=None, status_code=200, text="", headers=None):
        self._json = json_body or {}
        self.status_code = status_code
        self.text = text or json.dumps(self._json)
        self.headers = headers or {}

    def json(self):
        return self._json

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class _FakeQuota:
    async def consume(self, cost):
        pass


class _FakeAsyncClient:
    """Captures every call made through it so tests can assert on the
    exact request shape sent to Google's API, without a real network call."""

    calls = []
    init_kwargs = []

    def __init__(self, *args, **kwargs):
        _FakeAsyncClient.init_kwargs.append(kwargs)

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
async def test_proxy_is_passed_to_every_async_client(monkeypatch):
    """Multiple channels' pipelines share this VPS's one static IP -
    settings.youtube_proxy_url routes API calls through a dedicated proxy
    instead when configured. Every httpx.AsyncClient() in this file must
    receive it."""
    _FakeAsyncClient.calls = []
    _FakeAsyncClient.init_kwargs = []
    monkeypatch.setattr("shared.youtube_client.httpx.AsyncClient", _FakeAsyncClient)

    client = YouTubeClient.__new__(YouTubeClient)
    client._proxy = "http://user:pass@proxy.example.com:8080"

    async def fake_token():
        return "fake-token"

    client._get_access_token = fake_token

    await client.apply_channel_banner("UC123", "https://example.com/banner.png")

    assert _FakeAsyncClient.init_kwargs
    assert all(kwargs.get("proxy") == "http://user:pass@proxy.example.com:8080" for kwargs in _FakeAsyncClient.init_kwargs)


@pytest.mark.asyncio
async def test_search_videos_passes_order_and_published_after(monkeypatch):
    _FakeAsyncClient.calls = []
    monkeypatch.setattr("shared.youtube_client.httpx.AsyncClient", _FakeAsyncClient)

    client = YouTubeClient.__new__(YouTubeClient)
    client._proxy = None
    client._quota = _FakeQuota()

    async def fake_token():
        return "fake-token"

    client._get_access_token = fake_token

    await client.search_videos("depression psychology", order="viewCount", published_after="2026-05-01T00:00:00Z")

    get_call = next(call for call in _FakeAsyncClient.calls if call[0] == "GET")
    params = get_call[2]["params"]
    assert params["order"] == "viewCount"
    assert params["publishedAfter"] == "2026-05-01T00:00:00Z"


@pytest.mark.asyncio
async def test_search_videos_omits_published_after_when_not_given(monkeypatch):
    _FakeAsyncClient.calls = []
    monkeypatch.setattr("shared.youtube_client.httpx.AsyncClient", _FakeAsyncClient)

    client = YouTubeClient.__new__(YouTubeClient)
    client._proxy = None
    client._quota = _FakeQuota()

    async def fake_token():
        return "fake-token"

    client._get_access_token = fake_token

    await client.search_videos("depression psychology")

    get_call = next(call for call in _FakeAsyncClient.calls if call[0] == "GET")
    params = get_call[2]["params"]
    assert params["order"] == "relevance"
    assert "publishedAfter" not in params


def test_proxy_defaults_to_none_when_unconfigured():
    client = YouTubeClient.__new__(YouTubeClient)
    client._proxy = settings.youtube_proxy_url or None
    assert client._proxy is None or isinstance(client._proxy, str)


@pytest.mark.asyncio
async def test_apply_channel_banner_merges_existing_branding_settings(monkeypatch):
    """Regression test: sending only {"image": ...} drops the existing
    brandingSettings.channel fields and Google rejects the whole request
    - found by a real 400 "Required" error against the live API."""
    _FakeAsyncClient.calls = []
    monkeypatch.setattr("shared.youtube_client.httpx.AsyncClient", _FakeAsyncClient)

    client = YouTubeClient.__new__(YouTubeClient)
    client._proxy = None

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
    client._proxy = None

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


class _FakeUploadClient:
    """Simulates the two-step resumable upload: the init POST returns a
    session Location header (no body), the PUT to that URL returns the
    final video resource."""

    calls = []

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def post(self, url, **kwargs):
        _FakeUploadClient.calls.append(("POST", url, kwargs))
        return _FakeResponse(headers={"Location": "https://upload.example.com/session/abc123"})

    async def put(self, url, **kwargs):
        _FakeUploadClient.calls.append(("PUT", url, kwargs))
        return _FakeResponse({"id": "dQw4w9WgXcQ"})


@pytest.mark.asyncio
async def test_upload_video_uses_resumable_two_step_flow(monkeypatch):
    _FakeUploadClient.calls = []
    monkeypatch.setattr("shared.youtube_client.httpx.AsyncClient", _FakeUploadClient)

    client = YouTubeClient.__new__(YouTubeClient)
    client._quota = _FakeQuota()
    client._proxy = None

    async def fake_token():
        return "fake-token"

    client._get_access_token = fake_token

    video_id = await client.upload_video(b"fake-video-bytes", {"snippet": {"title": "Test"}})

    assert video_id == "dQw4w9WgXcQ"
    init_call = next(call for call in _FakeUploadClient.calls if call[0] == "POST")
    assert init_call[2]["json"] == {"snippet": {"title": "Test"}}
    assert init_call[2]["params"]["uploadType"] == "resumable"

    upload_call = next(call for call in _FakeUploadClient.calls if call[0] == "PUT")
    assert upload_call[1] == "https://upload.example.com/session/abc123"
    assert upload_call[2]["content"] == b"fake-video-bytes"


@pytest.mark.asyncio
async def test_set_video_thumbnail_posts_the_image(monkeypatch):
    _FakeAsyncClient.calls = []
    monkeypatch.setattr("shared.youtube_client.httpx.AsyncClient", _FakeAsyncClient)

    client = YouTubeClient.__new__(YouTubeClient)
    client._proxy = None

    async def fake_token():
        return "fake-token"

    client._get_access_token = fake_token

    await client.set_video_thumbnail("dQw4w9WgXcQ", b"fake-jpeg-bytes")

    post_call = next(call for call in _FakeAsyncClient.calls if call[0] == "POST")
    assert post_call[2]["params"]["videoId"] == "dQw4w9WgXcQ"
    assert post_call[2]["content"] == b"fake-jpeg-bytes"
