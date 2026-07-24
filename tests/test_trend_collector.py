from services.trend_collector.collector import _load_niche_keywords


def test_load_niche_keywords_reads_seed_config():
    keywords = _load_niche_keywords()
    assert "finance" in keywords
    assert isinstance(keywords["finance"], list)
    assert len(keywords["finance"]) > 0
