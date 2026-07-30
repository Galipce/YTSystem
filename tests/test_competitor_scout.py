from services.competitor_scout.generator import (
    LOOKBACK_DAYS,
    MIN_VIEW_COUNT,
    SEARCH_MAX_RESULTS,
    _sub_niches,
)


def test_min_view_count_and_lookback_are_sane():
    assert MIN_VIEW_COUNT == 1_000_000
    assert 0 < LOOKBACK_DAYS <= 365
    assert SEARCH_MAX_RESULTS > 0


def test_sub_niches_loads_real_config():
    sub_niches = _sub_niches()
    assert len(sub_niches) >= 5
    names = [sn["name"] for sn in sub_niches]
    assert "depression_psychology" in names
    for sn in sub_niches:
        assert sn["keywords"]
