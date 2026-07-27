from services.performance_analyzer.generator import SCHEMA, _retention_sample, _script_opening


def test_script_opening_truncates_to_word_limit():
    script = " ".join(f"word{i}" for i in range(300))
    opening = _script_opening(script, word_limit=150)
    assert len(opening.split()) == 150
    assert opening.split()[0] == "word0"


def test_script_opening_handles_missing_script():
    assert _script_opening(None) == "(no script text available)"


def test_retention_sample_handles_missing_curve():
    assert _retention_sample(None) == "(no retention data available)"


def test_retention_sample_downsamples():
    curve = [{"elapsedVideoTimeRatio": i / 100, "audienceWatchRatio": 1 - i / 100} for i in range(100)]
    sample = _retention_sample(curve, step=10)
    assert sample.count("->") == 10


def test_schema_enum_covers_expected_classifications():
    assert set(SCHEMA["properties"]["classification"]["enum"]) == {
        "hook",
        "thumbnail",
        "topic",
        "retention_pacing",
        "no_significant_issue",
        "insufficient_data",
    }
