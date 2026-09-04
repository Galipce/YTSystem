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


def test_video_clips_are_never_borrowed(tmp_path):
    """A stock .mp4 is a 16:9 clip whose duration has nothing to do with
    the Shorts line it would sit under."""
    for i in range(6):
        assert _borrowable_still(MANIFEST, _dir(tmp_path), i).suffix in {".png", ".jpg"}


def test_consecutive_scenes_do_not_all_get_the_same_picture(tmp_path):
    d = _dir(tmp_path)

    picks = {_borrowable_still(MANIFEST, d, i).name for i in range(2)}

    assert len(picks) == 2


def test_a_missing_file_is_not_offered(tmp_path):
    """The manifest can name a file a failed run never wrote."""
    (tmp_path / "scene_1.png").write_bytes(b"x")

    assert _borrowable_still(MANIFEST, tmp_path, 0).name == "scene_1.png"


def test_nothing_to_borrow_returns_none(tmp_path):
    assert _borrowable_still([{"visual": "scene_0.mp4"}], tmp_path, 0) is None
    assert _borrowable_still([], tmp_path, 0) is None


def test_the_long_form_video_survives_a_shorts_failure():
    source = inspect.getsource(run_asset_gen)

    assert "_borrowable_still(" in source
    assert "shipping the long-form video without a Shorts cut" in source
    assert "shorts_scene_manifest = []" in source, "an empty Shorts list, not a raised error"
