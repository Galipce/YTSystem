import pytest

from services.trend_collector.collector import _load_config, collect_youtube_autocomplete


def test_load_config_reads_seed_config():
    keywords, geos = _load_config()
    assert "finance_markets_daily" in keywords
    assert isinstance(keywords["finance_markets_daily"], list)
    assert len(keywords["finance_markets_daily"]) > 0
    assert "US" in geos
    assert len(geos) >= 5


@pytest.mark.asyncio
async def test_collect_youtube_autocomplete_real_call():
    """No API key/quota needed (public suggest endpoint) - added as a
    second demand signal after pytrends started failing every call with
    a 429 on the production VPS (rate-limited datacenter IP, not
    niche-specific - see collector.py's module docstring)."""
    try:
        rows = await collect_youtube_autocomplete({"psychology_behavior_daily": ["psychology facts"]}, ["US"])
    except Exception as exc:
        pytest.skip(f"YouTube autocomplete not reachable in this environment: {exc}")
    assert isinstance(rows, list)
    if rows:  # empty is possible (e.g. rate-limited here too) but shouldn't crash
        assert rows[0]["source"] == "youtube_autocomplete"
        assert rows[0]["category"] == "psychology_behavior_daily"
        assert rows[0]["metric_type"] == "suggestion_rank"
