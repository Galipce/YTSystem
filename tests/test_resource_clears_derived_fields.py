"""A re-source has to clear everything derived from the cut it replaces.

Two reasons, and they apply to each field the same way: the re-cut is a
different edit so the old value no longer describes it, and a stage that
claims on "this field is still empty" can never pick the video up again
while it is set.

vidpulse_score was cleared on that reasoning from the start.
metadata_description was not, and it stranded videos: metadata_gen
claims on `metadata_description.is_(None)`, so a re-sourced video
reached ASSEMBLED with a passing score and sat there - complete, through
every gate, invisible to the only stage that advances it to
PENDING_REVIEW. Found live 2026-09-11, three videos stranded, one for
eleven hours.

Clearing the chapters matters on its own terms too: they are real
audio-derived timestamps, and the video that stranded went from 45
scenes to 46, so the old ones pointed at the wrong moments.
"""

import inspect

from services.metadata_gen import generator as metadata_gen
from services.quality_gate import generator as quality_gate


def _resource_branch() -> str:
    source = inspect.getsource(quality_gate.run_quality_gate)
    start = source.index("if resource_it:")
    return source[start:start + 2000]


def test_the_resource_clears_every_field_a_later_stage_claims_on():
    branch = _resource_branch()

    for field in ("vidpulse_score", "metadata_description"):
        assert f"fresh_video.{field} = None" in branch, f"{field} survives the re-source"


def test_the_chapters_go_with_the_description():
    """Real audio-derived timestamps against a cut that no longer
    exists."""
    assert "fresh_video.metadata_chapters = None" in _resource_branch()


def test_metadata_gen_really_does_claim_on_an_empty_description():
    """The reason the above matters - if this claim ever changes, the
    coupling above should be revisited rather than silently kept."""
    source = inspect.getsource(metadata_gen.run_metadata_gen)

    assert "Video.metadata_description.is_(None)" in source


def test_the_re_cut_video_path_is_cleared_too():
    """The old render is about to be replaced; leaving the path set
    would point at a file the assembler overwrites mid-flight."""
    assert "fresh_video.video_path = None" in _resource_branch()
