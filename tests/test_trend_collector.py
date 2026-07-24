from services.trend_collector.collector import _load_config


def test_load_config_reads_seed_config():
    keywords, geos = _load_config()
    assert "finance_markets_weekly" in keywords
    assert isinstance(keywords["finance_markets_weekly"], list)
    assert len(keywords["finance_markets_weekly"]) > 0
    assert "US" in geos
    assert len(geos) >= 5
