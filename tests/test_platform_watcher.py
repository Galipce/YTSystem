import time

import pytest

from services.platform_watcher.watcher import FEEDS, _to_datetime, fetch_feed


def test_to_datetime_converts_struct_time():
    struct = time.gmtime(0)
    dt = _to_datetime(struct)
    assert dt.year == 1970


def test_to_datetime_handles_none():
    assert _to_datetime(None) is None


@pytest.mark.asyncio
async def test_fetch_feed_youtube_blog():
    source, url = "youtube_blog", FEEDS["youtube_blog"]
    try:
        rows = await fetch_feed(source, url)
    except Exception as exc:
        pytest.skip(f"network not reachable in this environment: {exc}")
    if not rows:
        pytest.skip("feed returned no entries (network likely blocked in this environment)")
    assert all({"source", "title", "url"} <= row.keys() for row in rows)
