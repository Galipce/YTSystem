"""No video may sit in a working state with nothing able to claim it.

STALE_CHECKS re-triggers a stage using the same conditions that stage
claims on. A video that falls outside those conditions is therefore
invisible to the stage AND to the healer meant to rescue it: it waits
forever, and the only thing that notices is a person looking at the
dashboard.

That happened on 2026-09-11. Three videos sat in ASSEMBLED - rendered,
thumbnailed, scored, every gate passed - because a coherence re-source
left `metadata_description` set and metadata_gen claims on
`metadata_description.is_(None)`. One had been waiting eleven hours.

The field bug is fixed at its source in quality_gate. This sweep exists
because the *shape* recurs whenever a claim condition and a healer
condition drift apart, and the shape is what leaves videos parked with
no error anywhere.
"""

import inspect

from scheduler.main import (
    STRANDED_AFTER_MINUTES,
    _release_stranded,
    self_heal_pipeline,
)


def test_the_sweep_runs_on_every_heal_tick():
    assert "_release_stranded" in inspect.getsource(self_heal_pipeline)


def test_it_waits_longer_than_the_slowest_stage_before_acting():
    """An assemble takes 30-60 minutes and a VidPulse analysis 35-51, on
    top of a 100-minute claim grace. A sweep that fired sooner would be
    yanking videos out from under running jobs."""
    assert STRANDED_AFTER_MINUTES >= 150


def test_it_covers_every_state_a_video_can_wait_in():
    """A gap here is exactly the bug: one uncovered state is one place a
    video can sit forever."""
    source = inspect.getsource(_release_stranded)

    for state in ("IDEA", "SCRIPTED", "ORIGINALITY_PASSED", "ASSETS_READY", "ASSEMBLED"):
        assert f"VideoState.{state}" in source, f"{state} is not swept"


def test_every_swept_state_has_a_stage_that_owns_it():
    """Releasing a claim is not enough on its own - something has to be
    told to come and take the video."""
    source = inspect.getsource(_release_stranded)

    for queue in ("script_gen", "originality_gate", "asset_gen", "assembler", "quality_gate"):
        assert queue in source, f"no owner mapped for {queue}"


def test_it_releases_a_dead_claim():
    """The common case after a deploy: the job died, the claim did not."""
    source = inspect.getsource(_release_stranded)

    assert "video.claimed_at = None" in source


def test_it_does_not_flood_the_queue_it_is_rescuing():
    """The stage may already have work waiting; piling on more helps
    nothing and hides the real depth."""
    source = inspect.getsource(_release_stranded)

    assert "queue_depth(" in source
    assert "STALE_ENQUEUE_CEILING" in source


def test_it_is_loud_rather_than_quietly_self_healing():
    """A video that needs rescuing is a bug somewhere upstream. Fixing it
    silently every ten minutes would hide the cause - which is how the
    eleven-hour wait went unnoticed."""
    source = inspect.getsource(_release_stranded)

    assert "logger.warning" in source
    assert "notify_telegram" in source
