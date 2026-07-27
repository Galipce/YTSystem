from shared.config import settings


def test_vidpulse_score_threshold_is_sane():
    assert 0.0 < settings.vidpulse_score_threshold <= 100.0


def test_vidpulse_api_base_is_configured():
    assert settings.vidpulse_api_base
