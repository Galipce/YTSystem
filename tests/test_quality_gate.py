from services.quality_gate.generator import _evaluate
from shared.config import settings


def test_evaluate_passes_when_both_bars_clear():
    passed, reason = _evaluate(pulse_score=80.1, hook_score=72.0)
    assert passed is True
    assert reason is None


def test_evaluate_fails_on_low_aggregate_even_with_good_hook():
    passed, reason = _evaluate(pulse_score=50.0, hook_score=90.0)
    assert passed is False
    assert "pulse_score" in reason


def test_evaluate_fails_on_weak_hook_even_with_good_aggregate():
    # the real scenario this floor exists for: strong other sub-scores
    # masking a weak hook in the aggregate.
    passed, reason = _evaluate(pulse_score=85.0, hook_score=30.0)
    assert passed is False
    assert "hook_score" in reason


def test_vidpulse_score_threshold_is_sane():
    assert 0.0 < settings.vidpulse_score_threshold <= 100.0


def test_vidpulse_score_threshold_matches_claude_md_pilot_convention():
    # CLAUDE.md section 5.2 established >=70 as this project's own
    # pilot-quality bar (used for niche_analyzer too) - quality_gate
    # aligns to the same number rather than an independent guess.
    assert settings.vidpulse_score_threshold == 70.0


def test_vidpulse_hook_score_floor_is_sane_and_below_threshold():
    assert 0.0 < settings.vidpulse_hook_score_floor < settings.vidpulse_score_threshold


def test_vidpulse_api_base_is_configured():
    assert settings.vidpulse_api_base
