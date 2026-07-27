import time

import pytest

from services.platform_watcher.watcher import FEEDS, PROMPT_PATH, SUMMARY_SCHEMA, _to_datetime, fetch_feed


def test_prompt_template_formats_with_row_fields():
    template = PROMPT_PATH.read_text(encoding="utf-8")
    formatted = template.format(title="New monetization policy", source="youtube_blog", summary="Some raw text.")
    assert "New monetization policy" in formatted
    assert "Some raw text." in formatted


def test_summary_schema_requires_ai_summary_and_relevance():
    assert set(SUMMARY_SCHEMA["required"]) == {"ai_summary", "relevance"}
    assert SUMMARY_SCHEMA["properties"]["relevance"]["enum"] == ["high", "medium", "low"]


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
