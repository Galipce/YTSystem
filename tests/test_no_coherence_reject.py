"""Coherence must never be the reason a finished video is thrown away.

It is a judgement about pictures, and everything behind it is complete:
script, narration, render, metadata. Every video already passes a human
review gate before upload (CLAUDE.md section 6), so a visual doubt
belongs in front of that human, not in the bin.

Rejecting on it cost 56 fully-rendered videos, then looped the survivors
through render-and-reject cycles for two days while the queue starved.
"""

import inspect

from services.quality_gate.generator import _evaluate, run_quality_gate
from shared.config import settings


def _source() -> str:
    return inspect.getsource(run_quality_gate)


def test_an_exhausted_retry_budget_does_not_reject():
    source = _source()

    assert 'passed, fail_reason = False, f"edit_coherence failed' not in source
    assert "passing to human review with the verdict recorded" in source


def test_the_verdict_still_reaches_the_reviewer():
    """Passing it on silently would be worse than rejecting - the human
    has to know what to look at."""
    source = _source()

    assert "fresh_video.edit_coherence_passed = coherence_passed" in source
    assert "notify_telegram(" in source


def test_re_sourcing_is_still_tried_first():
    """Showing a human a fixable problem is the fallback, not the plan."""
    source = _source()

    assert "resource_it = True" in source
    assert "COHERENCE_RESOURCE_ATTEMPTS" in source


def test_content_bars_still_reject():
    """Only the visual judgement stops being fatal. A weak hook or a low
    score is about the video itself and no amount of re-sourcing fixes
    it."""
    passed, reason = _evaluate(settings.vidpulse_score_threshold - 1, 90.0, 0.1)
    assert passed is False and "pulse_score" in reason

    passed, reason = _evaluate(95.0, 1.0, 0.1)
    assert passed is False and "hook_score" in reason


def test_the_ai_ceiling_still_rejects():
    """The inauthentic-content guard from CLAUDE.md section 2 is a policy
    limit, not a quality opinion."""
    passed, reason = _evaluate(95.0, 90.0, settings.ai_visual_ratio_max + 0.01)

    assert passed is False and "ai_visual_ratio" in reason
