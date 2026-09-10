"""A coherence complaint about two frames should cost two scenes.

The verdict names them - "Frame 1 is unrelated", "Frames 1, 3 and 6 are
generic" - but nothing read those numbers, so a re-source rebuilt every
scene in the video. On a fifty-scene video that is roughly an hour of
picking, generating and re-encoding to replace two pictures, against a
stage that runs one job at a time, with every other video queued behind
it.

The pieces to do it properly were already there: the coherence check
labels its contact sheet in the order of the sampled frames, each
sampled frame is named frame_<scene>.jpg, and the assembler already
reuses any clip whose scene is unchanged. All that was missing was
carrying the frame numbers across.
"""

import inspect
import tempfile
from pathlib import Path

import pytest

from services.asset_gen import generator as asset_gen
from services.quality_gate.generator import flagged_scene_indices


@pytest.fixture
def video_dir():
    """Six sampled frames, taken every eight scenes - the real shape."""
    d = Path(tempfile.mkdtemp())
    (d / "coherence_frames").mkdir()
    for scene in (0, 8, 16, 24, 32, 40):
        (d / "coherence_frames" / f"frame_{scene}.jpg").write_bytes(b"x")
    return d


def test_a_single_named_frame_maps_to_its_scene(video_dir):
    assert flagged_scene_indices("Frame 1 is unrelated to the narration.", video_dir) == [0]


def test_a_list_of_frames_maps_to_all_of_them(video_dir):
    """Frame 6 is scene 40, not scene 6 - the sampling is every eighth
    scene, and reading the number as a scene index would repair the
    wrong pictures."""
    assert flagged_scene_indices("Frames 1, 3 and 6 are generic.", video_dir) == [0, 16, 40]


def test_a_range_is_expanded(video_dir):
    assert flagged_scene_indices("The frames 2-4 do not match.", video_dir) == [8, 16, 24]


def test_a_verdict_naming_no_frame_asks_for_a_full_rebuild(video_dir):
    """"The edit feels templated" is about the whole cut. Returning
    nothing is what tells the caller to re-source everything."""
    assert flagged_scene_indices("The edit feels templated overall.", video_dir) == []


def test_a_frame_number_out_of_range_is_ignored(video_dir):
    """A model naming a frame that was never sent must not index into
    the list and repair something arbitrary."""
    assert flagged_scene_indices("Frame 99 is bad.", video_dir) == []


def test_no_frames_on_disk_is_not_a_crash():
    empty = Path(tempfile.mkdtemp())
    assert flagged_scene_indices("Frame 1 is unrelated.", empty) == []


def test_quality_gate_records_the_flagged_scenes_for_asset_gen():
    from services.quality_gate.generator import run_quality_gate

    source = inspect.getsource(run_quality_gate)

    assert "flagged_scene_indices(coherence_reason, video_dir)" in source
    assert 'manifest["revisual_scenes"] = flagged' in source


def test_asset_gen_keeps_every_scene_it_was_not_asked_to_repair():
    source = inspect.getsource(asset_gen)

    assert 'targeted = set((prior_manifest or {}).get("revisual_scenes") or [])' in source
    assert "if targeted and i not in targeted and i < len(prior_scenes):" in source
    assert "scene_manifest.append(prior_scenes[i])" in source


def test_an_untargeted_resource_still_rebuilds_everything():
    """The fallback has to stay: a verdict with no frame numbers, and
    every re-source from before this existed, must still work."""
    source = inspect.getsource(asset_gen)
    guard = source.index("if targeted and i not in targeted")

    assert "if targeted" in source[:guard], "the skip is conditional on having targets"
