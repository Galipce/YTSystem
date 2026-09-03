"""The backlog of videos discarded before coherence became a re-source.

56 fully-rendered videos were rejected on edit_coherence (35 Mind
Patterns, 21 Delta Ledger). Their scripts, narration audio and renders
are all still on disk - only the visuals were wrong, and the check that
should have caught them was down when they were built.
"""

import inspect

from scheduler.main import (
    COHERENCE_REVIVE_PER_TICK,
    WorkerSettings,
    revive_coherence_rejects,
)


def _source() -> str:
    return inspect.getsource(revive_coherence_rejects)


def test_the_job_is_actually_scheduled():
    """A revive nothing runs is a backlog that never drains."""
    names = [getattr(c, "name", "") or getattr(c, "coroutine", None).__name__ for c in WorkerSettings.cron_jobs]

    assert any(n.endswith("revive_coherence_rejects") for n in names), names


def test_it_drains_slowly():
    """assembler and quality_gate each run one job at a time, so reviving
    the whole backlog at once would only build a queue that starves
    whatever new video the channel wants today."""
    assert COHERENCE_REVIVE_PER_TICK == 2
    assert "limit(COHERENCE_REVIVE_PER_TICK)" in _source()


def test_only_coherence_rejections_are_revived():
    """A weak hook or too much AI imagery is not fixed by re-picking
    scenes; those stay rejected."""
    source = _source()

    assert 'like("%edit_coherence failed%")' in source
    assert "VideoState.REJECTED" in source


def test_it_needs_a_manifest_to_reuse():
    """Without one there is no narration to reuse, so the retry would
    re-synthesise everything - the exact cost this avoids."""
    assert "Video.assets_manifest.isnot(None)" in _source()


def test_oldest_first():
    assert "Video.updated_at.asc()" in _source()


def test_the_stale_verdict_is_cleared():
    source = _source()

    for field in ("vidpulse_score", "edit_coherence_passed", "video_path", "claimed_at"):
        assert f"video.{field} = None" in source


def test_the_revived_video_is_actually_queued():
    """Changing the row without enqueuing leaves it waiting for a cron
    tick that may be hours away."""
    assert 'enqueue("generate_assets", queue_name="asset_gen")' in _source()


def test_a_paused_channel_is_left_alone():
    """Pausing a channel means "do not spend the pipeline on this", and
    the stages behind the revive run one job at a time - so reviving a
    paused channel's backlog takes the slot from the active one."""
    source = _source()

    assert 'Channel.status == "active"' in source
