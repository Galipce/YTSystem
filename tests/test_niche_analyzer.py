from services.niche_analyzer.scorer import _load_config, _rpm_score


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
    rpm_doc = {"base_rpm_US": {"finance_markets_weekly": {"rpm_low": 28, "rpm_high": 40}}, "country_multiplier": {"US": 1.0}}
    assert _rpm_score("nonexistent_niche", "US", rpm_doc) == 0.0
