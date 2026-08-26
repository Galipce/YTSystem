import pytest

from services.niche_analyzer.scorer import _load_config, _rpm_score, _youtube_signals


def test_load_config_matches_categories_to_rpm_table():
    categories, geos, rpm_doc = _load_config()
    assert categories, "expected at least one seeded category"
    assert geos, "expected at least one geo"
    for entry in categories:
        assert entry["niche"] in rpm_doc["base_rpm_US"], f"{entry['niche']} missing from base_rpm_US"
    for geo in geos:
        assert geo in rpm_doc["country_multiplier"], f"{geo} missing from country_multiplier"


def test_rpm_score_scales_with_country_multiplier():
    _, _, rpm_doc = _load_config()
    niche = next(iter(rpm_doc["base_rpm_US"]))

    us_score = _rpm_score(niche, "US", rpm_doc)
    au_score = _rpm_score(niche, "AU", rpm_doc)  # AU multiplier (1.11) > US (1.00)
    gb_score = _rpm_score(niche, "GB", rpm_doc)  # GB multiplier (0.36) < US

    assert au_score > us_score > gb_score


def test_rpm_score_highest_combo_scores_100():
    _, _, rpm_doc = _load_config()
    combos = {
        (n, g): (b["rpm_low"] + b["rpm_high"]) / 2 * m
        for n, b in rpm_doc["base_rpm_US"].items()
        for g, m in rpm_doc["country_multiplier"].items()
    }
    top_niche, top_geo = max(combos, key=combos.get)
    assert _rpm_score(top_niche, top_geo, rpm_doc) == 100.0


def test_rpm_score_unknown_niche_is_zero():
    rpm_doc = {"base_rpm_US": {"finance_markets_daily": {"rpm_low": 28, "rpm_high": 40}}, "country_multiplier": {"US": 1.0}}
    assert _rpm_score("nonexistent_niche", "US", rpm_doc) == 0.0


async def test_youtube_signals_uses_ytdlp_not_the_data_api(monkeypatch):
    """The whole point of the 2026-08-26 change: this path must cost
    zero YouTube Data API quota. A regression here doesn't fail loudly -
    it just silently starts consuming a channel's upload budget again
    (which is what blocked a real Shorts upload), so it's pinned."""
    calls = {}

    def _fake_search(keyword, max_results):
        calls["keyword"] = keyword
        calls["max_results"] = max_results
        return [1_000_000, 3_000_000], [600_000, 1_200_000]

    monkeypatch.setattr("services.niche_analyzer.scorer._ytdlp_search", _fake_search)
    competition, demand_proxy = await _youtube_signals("budgeting")

    assert calls["keyword"] == "budgeting"
    # avg subs 2M against a 5M cap -> 60% headroom left
    assert competition == pytest.approx(60.0)
    # avg views 900k against a 3M cap
    assert demand_proxy == pytest.approx(30.0)


async def test_youtube_signals_falls_back_to_neutral_on_scrape_failure(monkeypatch):
    """yt-dlp scrapes public pages, so it breaks in ways an API doesn't
    (YouTube markup changes, rate limiting). One niche failing must not
    take down a whole scoring run - it degrades to the same neutral
    defaults the old API path used."""

    def _boom(keyword, max_results):
        raise RuntimeError("yt-dlp extractor broke")

    monkeypatch.setattr("services.niche_analyzer.scorer._ytdlp_search", _boom)
    assert await _youtube_signals("anything") == (50.0, 40.0)
