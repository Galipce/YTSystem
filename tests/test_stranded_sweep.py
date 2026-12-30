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
    told to come and take the video.

    The mapping lives in _owning_stage, which routes on how far the video
    actually got rather than on its state alone."""
    from scheduler.main import _owning_stage

    source = inspect.getsource(_owning_stage)

    for queue in (
        "script_gen", "originality_gate", "asset_gen",
        "assembler", "quality_gate", "thumbnail_gen", "metadata_gen",
    ):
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


# ── routing by position, not by state ─────────────────────────────────────

def _video(state, *, score=None, thumb=None, metadata=None, facts=None):
    import types
    return types.SimpleNamespace(
        state=state, vidpulse_score=score, thumbnail_path=thumb, metadata_description=metadata,
        fact_check=facts, assets_manifest=None,
    )


def test_assembled_routes_by_how_far_the_video_actually_got():
    """ASSEMBLED belongs to three different stages depending on what the
    video already has. The first version of this sweep routed on state
    alone, always re-triggered quality_gate, and quality_gate claims on
    vidpulse_score being null - so for a scored video it found nothing.
    Seven finished videos sat four days behind that no-op, with the sweep
    firing every ten minutes."""
    from scheduler.main import _owning_stage
    from shared.models import VideoState

    A = VideoState.ASSEMBLED
    assert _owning_stage(_video(A, thumb="t"))[0] == "quality_gate"
    assert _owning_stage(_video(A, score=88.0))[0] == "thumbnail_gen"
    assert _owning_stage(_video(A, score=88.0, thumb="t"))[0] == "metadata_gen"


def test_a_complete_but_unclaimable_video_has_no_owner():
    """Scored, thumbnailed and carrying metadata means every claim
    excludes it - a bug, not a wait, and the caller repairs it."""
    from scheduler.main import _owning_stage
    from shared.models import VideoState

    assert _owning_stage(_video(VideoState.ASSEMBLED, score=88.0, thumb="t", metadata="d")) is None


def test_the_earlier_states_each_have_one_owner():
    from scheduler.main import _owning_stage
    from shared.models import VideoState

    for state, queue in [
        (VideoState.IDEA, "script_gen"),
        (VideoState.SCRIPTED, "originality_gate"),
        (VideoState.ORIGINALITY_PASSED, "script_gen"),  # spec 0030: the fact check comes first
        (VideoState.ASSETS_READY, "assembler"),
    ]:
        assert _owning_stage(_video(state))[0] == queue
    checked = _video(VideoState.ORIGINALITY_PASSED, facts={"status": "passed"})
    assert _owning_stage(checked) == ("asset_gen", "generate_assets")


def test_the_unclaimable_case_clears_the_field_that_blocks_it():
    """Releasing a claim does not help a video no stage wants. The stale
    metadata describes a cut a re-source replaced, and its chapters point
    into a video that no longer exists - clearing it is both the unblock
    and the right thing to do with it."""
    source = inspect.getsource(_release_stranded)

    assert "video.metadata_description = None" in source
    assert "video.metadata_chapters = None" in source
    assert '("metadata_gen", "generate_metadata")' in source


def test_a_paused_channels_videos_are_not_treated_as_stranded():
    """claim_oldest_video filters on Channel.status, so a paused
    channel's videos cannot be claimed by design - they are waiting, not
    stuck.

    Without this the sweep releases their claims and re-triggers their
    stage every ten minutes forever, and the stage skips them every time.
    Measured 2026-09-17 after mind_patterns was paused to let
    delta_ledger through: 179 warnings across 28 videos in three hours,
    each one a Telegram notification once that is configured."""
    source = inspect.getsource(_release_stranded)

    assert 'Channel.status == "active"' in source
    assert "join(Channel" in source
