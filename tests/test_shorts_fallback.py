"""One Shorts image failure used to destroy the long-form video with it.

Found live 2026-09-04: Kie.ai ran out of credits ("Credits insufficient")
and killed asset_gen jobs after roughly eight minutes of completed scene
work each - every long-form scene already sourced and narrated went with
them, because the Shorts loop had no fallback while the per-scene loop
above it did.

The long-form video is the deliverable; the Shorts cut is a companion.
"""

import inspect

from pathlib import Path

from services.asset_gen.generator import _borrowable_still, run_asset_gen

MANIFEST = [
    {"visual": "scene_0.mp4", "source": "pixabay_video"},
    {"visual": "scene_1.png", "source": "ai_generated"},
    {"visual": "scene_2.jpg", "source": "pixabay_image"},
]


def _dir(tmp_path):
    for name in ("scene_1.png", "scene_2.jpg"):
        (tmp_path / name).write_bytes(b"x")
    return tmp_path


def test_a_still_is_borrowed_from_the_long_form_cut(tmp_path):
    picked = _borrowable_still(MANIFEST, _dir(tmp_path), 0)

    assert picked is not None
    assert picked.name in {"scene_1.png", "scene_2.jpg"}


def test_stills_are_preferred_over_clips(tmp_path):
    """A clip's own pacing has nothing to do with the line it would now
    sit under, so a still is the better borrow when one exists."""
    for i in range(6):
        assert _borrowable_still(MANIFEST, _dir(tmp_path), i).suffix in {".png", ".jpg"}


def test_a_clip_is_borrowed_when_there_is_no_still(tmp_path):
    """Delta's searches return mostly footage, so a whole video can be
    sourced without a single still. Returning None there meant raising,
    which discarded the entire job - how a drained Kie.ai balance kept
    killing jobs after the still-borrowing fallback went in."""
    (tmp_path / "scene_0.mp4").write_bytes(b"x")

    picked = _borrowable_still([{"visual": "scene_0.mp4"}], tmp_path, 0)

    assert picked is not None and picked.suffix == ".mp4"


def test_consecutive_scenes_do_not_all_get_the_same_picture(tmp_path):
    d = _dir(tmp_path)

    picks = {_borrowable_still(MANIFEST, d, i).name for i in range(2)}

    assert len(picks) == 2


def test_a_missing_file_is_not_offered(tmp_path):
    """The manifest can name a file a failed run never wrote."""
    (tmp_path / "scene_1.png").write_bytes(b"x")

    assert _borrowable_still(MANIFEST, tmp_path, 0).name == "scene_1.png"


def test_nothing_to_borrow_returns_none(tmp_path):
    assert _borrowable_still([], tmp_path, 0) is None
    assert _borrowable_still([{"visual": "missing.mp4"}], tmp_path, 0) is None


def test_the_long_form_video_survives_a_shorts_failure():
    source = inspect.getsource(run_asset_gen)

    assert "_borrowable_still(" in source
    assert "shipping the long-form video without a Shorts cut" in source
    assert "shorts_scene_manifest = []" in source, "an empty Shorts list, not a raised error"


def test_a_scene_with_no_visual_at_all_reuses_rather_than_dying():
    """Both paths fail together when the image provider is drained: the
    prompts say abstract slices are expected to find no stock and fall
    back to generation, so a dead generator makes stock-then-generate a
    dead end. Raising there discards every scene already built - which is
    how a drained Kie.ai balance cost whole jobs on 2026-09-04.

    A repeated picture is a real cost; it is what the coherence check
    calls templated. But that check now sends a video back for fresh
    visuals instead of binning it, so a repeat is recoverable and a dead
    job is not.
    """
    source = inspect.getsource(run_asset_gen)

    assert '"reused_clip" if borrowed.suffix' in source, 'the borrowed visual is labelled by what it is'
    assert 'reused_still' in source
    assert "has neither generated nor stock visual" in source


def test_a_reused_still_is_marked_unverified():
    """It never passed a relevance check against its own narration, and
    downstream has to be able to tell."""
    source = inspect.getsource(run_asset_gen)

    reuse_block = source[source.index('reused_clip'):]
    assert '"relevance_verified": False' in reuse_block[:400]


def test_the_scene_still_gets_its_narration():
    """Borrowing a picture must not cost the scene its audio - the
    assembler pairs them by manifest entry."""
    source = inspect.getsource(run_asset_gen)

    reuse_block = source[source.index('reused_clip'):]
    assert "_synthesize_cached(" in reuse_block[:600]
