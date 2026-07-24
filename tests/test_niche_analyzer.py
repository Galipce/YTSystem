from services.niche_analyzer.scorer import _load_config, _rpm_score


def test_load_config_matches_niches_to_rpm_table():
    niches, rpm_table = _load_config()
    assert niches, "expected at least one seeded niche"
    for entry in niches:
        assert entry["niche"] in rpm_table, f"{entry['niche']} missing from rpm-benchmarks.yaml"


def test_rpm_score_highest_rpm_niche_scores_100():
    _, rpm_table = _load_config()
    midpoints = {n: (e["rpm_low"] + e["rpm_high"]) / 2 for n, e in rpm_table.items()}
    top_niche = max(midpoints, key=midpoints.get)

    top_score = _rpm_score(top_niche, rpm_table)
    gaming_score = _rpm_score("gaming_entertainment", rpm_table)

    assert top_score == 100.0
    assert gaming_score < top_score


def test_rpm_score_unknown_niche_is_zero():
    assert _rpm_score("nonexistent_niche", {"finance": {"rpm_low": 28, "rpm_high": 40}}) == 0.0
