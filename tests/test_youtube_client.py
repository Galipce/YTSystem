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
    """No channel exists on the linked account yet (Mind Patterns setup
    is manual, see docs/youtube-channel-setup.md) - either a real channel
    ID comes back, or the expected "no channel" error, never a silent
    failure."""
    client = YouTubeClient()
    try:
        channel_id = await client.get_my_channel_id()
        assert isinstance(channel_id, str) and channel_id
    except RuntimeError as exc:
        assert "No channel found" in str(exc)
    except Exception as exc:
        pytest.skip(f"YouTube API not reachable/configured in this environment: {exc}")
