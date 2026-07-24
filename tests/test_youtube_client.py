import pytest

from shared.youtube_client import YouTubeClient


@pytest.mark.asyncio
async def test_get_trending_videos_real_call():
    client = YouTubeClient()
    try:
        videos = await client.get_trending_videos(region_code="US", max_results=2)
    except Exception as exc:
        pytest.skip(f"YouTube API not reachable/configured in this environment: {exc}")
    assert isinstance(videos, list)
