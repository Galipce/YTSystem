"""A coherence failure is a fault in the visuals, not in the video.

The script, the narration audio and the render are all fine when this
check fails - only the picture over some lines is wrong. Rejecting
outright threw all of it away: 56 fully-rendered videos were discarded
this way across the two channels (35 Mind Patterns, 21 Delta Ledger),
including one whose flagged frames were a quarry over a data-centre line
and a 3D padlock render - both of which the stock bar already forbids,
and both of which got in while the vision check was down.

Re-sourcing costs almost nothing now: asset_gen reuses the narration from
the manifest, so there is no TTS spend, and the relevance check runs in
~3s per candidate.
"""

import inspect

from services.quality_gate.generator import (
    COHERENCE_RESOURCE_ATTEMPTS,
    COHERENCE_RETRY_MARK,
    _evaluate,
    run_quality_gate,
)
from shared.config import settings


def _source() -> str:
    return inspect.getsource(run_quality_gate)


def test_a_coherence_failure_goes_back_for_visuals_not_to_the_bin():
    source = _source()

    assert "fresh_video.state = VideoState.ORIGINALITY_PASSED" in source
    assert 'enqueue_up_to("generate_assets", "asset_gen"' in source


def test_the_retry_is_bounded():
    """Unbounded, a video whose script asks for unfilmable imagery would
    grind the same loop forever."""
    source = _source()

    assert "COHERENCE_RESOURCE_ATTEMPTS" in source
    assert COHERENCE_RESOURCE_ATTEMPTS >= 0
    assert isinstance(COHERENCE_RESOURCE_ATTEMPTS, int)


def test_the_budget_is_one_setting_both_sides_read():
    """The gate and the reviver each had their own copy of this number,
    kept in step by a test. A revival that hands back a video the gate
    will not re-source is a re-render for nothing, so they now read the
    same setting and cannot drift."""
    from scheduler.main import COHERENCE_RESOURCE_ATTEMPTS as revive_budget

    assert revive_budget == COHERENCE_RESOURCE_ATTEMPTS == settings.coherence_resource_attempts


def test_a_coherence_failure_still_costs_a_re_source(monkeypatch):
    """The budget must not be zero.

    It was set to 0 on 2026-09-08 to clear a throughput backlog: each
    re-source is a re-render plus a re-analysis against a single slot.
    Put back to 2 on 2026-09-09, because that reasoning weighed the cost
    and ignored what was being skipped. The verdicts going unactioned
    said "frames unrelated to their narration" and "the edit feels
    templated" - CLAUDE.md section 2's inauthentic-content risk in the
    gate's own words.

    A gate that catches that is doing its job. The answer is to fix the
    visuals, not to stop asking - and at 0 the video reached a human
    with the fault intact, which moved the work rather than doing it."""
    assert settings.coherence_resource_attempts >= 1, (
        "a coherence failure must send the video back for fresh visuals"
    )
    assert 0 < settings.coherence_resource_attempts, (
        "`retries < attempts` has to be true on the first failure"
    )



def test_the_stale_score_is_cleared_with_the_re_cut():
    """The re-cut is a different edit, so the old score no longer
    describes it - and leaving it set would stop the gate from ever
    claiming the video again, stranding it silently."""
    source = _source()

    assert "fresh_video.vidpulse_score = None" in source
    assert "fresh_video.video_path = None" in source


def test_the_retry_is_recorded_in_the_video_history():
    """Counted from the transition log rather than a new column, so the
    budget needs no migration and stays visible where someone debugging
    the video will actually look."""
    source = _source()

    assert "COHERENCE_RETRY_MARK" in source
    assert COHERENCE_RETRY_MARK == "coherence retry"


def test_only_coherence_gets_this_treatment():
    """Re-sourcing a few scenes does not fix a weak hook, a low pulse
    score, or too much AI imagery - those still reject."""
    source = _source()

    assert "resource_it = False" in source
    assert "if passed and not coherence_passed:" in source


def test_the_other_bars_still_block():
    threshold = settings.vidpulse_score_threshold

    passed, reason = _evaluate(threshold - 1, 90.0, 0.1)
    assert passed is False and "pulse_score" in reason

    passed, reason = _evaluate(95.0, 1.0, 0.1)
    assert passed is False and "hook_score" in reason

    passed, reason = _evaluate(95.0, 90.0, settings.ai_visual_ratio_max + 0.01)
    assert passed is False and "ai_visual_ratio" in reason


def test_a_clean_video_still_passes():
    assert _evaluate(95.0, 90.0, 0.2) == (True, None)
