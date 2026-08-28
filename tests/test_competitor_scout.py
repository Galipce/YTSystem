import pytest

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


@pytest.mark.parametrize("slug", ["mind_patterns", "delta_ledger"])
def test_sub_niches_loads_real_config(slug):
    sub_niches = _sub_niches(slug)
    assert len(sub_niches) >= 5
    for sn in sub_niches:
        assert sn["name"]
        assert sn["keywords"], f"{sn['name']} has no search keywords to scout with"


def test_mind_patterns_keeps_its_psychology_sub_niches():
    assert "depression_psychology" in [sn["name"] for sn in _sub_niches("mind_patterns")]
