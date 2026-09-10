"""Eight finished videos shipped with no Shorts cut, and nothing could
give them one.

All eight have a `shorts_segment` from script_gen and a complete
long-form manifest, and all eight were built on 2026-08-22/23 - before
`_borrowable_still` existed. In that window one Kie.ai image failure ran
`shorts_scene_manifest = []; break`, emptying the whole Shorts manifest,
and the video shipped long-form only. The fallback added on 2026-09-04
prevents new losses but does not go back for those.

Shorts generation only ever ran inside a full asset_gen pass, and the
render only inside a full assemble_video pass, so the only way to
recover one was to rebuild the entire video - fifty scenes, and for
videos already approved, a second trip through the gates.

The backfill deliberately never calls image generation: the long-form
visuals are already on disk, so the cut is built from those plus
narration audio, which is free on Magpie. That removes the dependency
whose failure caused this.
"""

import inspect

from services.asset_gen import generator
from services.assembler import renderer


def test_both_halves_can_reach_every_name_they_use():
    """Three separate fixes in this codebase have called a name the
    module never imported. Import is the cheap check that catches it."""
    for name in ("backfill_shorts", "SHORTS_ONLY_SCHEMA", "MEDIA_ROOT", "get_channel", "logger"):
        assert hasattr(generator, name), f"asset_gen is missing {name}"

    for name in (
        "render_shorts_only", "MEDIA_ROOT", "SHORTS_WIDTH", "SHORTS_HEIGHT",
        "_render_clip", "_concat", "_normalize_loudness", "StateTransition", "logger",
    ):
        assert hasattr(renderer, name), f"assembler is missing {name}"


def test_the_backfill_never_calls_image_generation():
    """The whole point. Kie.ai failing is what lost these cuts; a
    recovery that depends on Kie.ai can lose them the same way."""
    source = inspect.getsource(generator.backfill_shorts)
    # The docstring names Kie.ai as the cause, so check for the call, not
    # the word.
    body = source[source.index('"""', source.index('"""') + 3) + 3:]

    assert "generate_image" not in body, "backfill must not depend on image generation"
    assert "_borrowable_still" in body, "it builds on the long-form visuals already on disk"


def test_the_backfill_still_synthesises_narration():
    """Borrowing pictures is fine; the words are specific to the Shorts
    segment and have to be spoken."""
    source = inspect.getsource(generator.backfill_shorts)

    assert "_synthesize_cached" in source


def test_the_shorts_only_schema_asks_for_nothing_it_does_not_need():
    """The full SCENE_SCHEMA would make the model re-emit every long-form
    scene verbatim - fifty of them here - to get a handful of Shorts
    lines back."""
    props = generator.SHORTS_ONLY_SCHEMA["properties"]

    assert set(props) == {"shorts_scenes"}
    assert set(props["shorts_scenes"]["items"]["properties"]) == {"narration"}


def test_neither_half_touches_the_long_form_video():
    """These run on finished videos, some already approved. The
    long-form render must not be rebuilt or repointed."""
    backfill = inspect.getsource(generator.backfill_shorts)
    render = inspect.getsource(renderer.render_shorts_only)

    assert "video_path" not in backfill.replace("shorts_video_path", "")
    assert 'fresh.video_path' not in render
    assert 'fresh.shorts_video_path = f"{video_id}/shorts.mp4"' in render


def test_both_halves_refuse_when_there_is_nothing_to_do():
    """Re-running must be safe: no segment, no long-form manifest, or a
    Shorts cut already present all mean stop."""
    backfill = inspect.getsource(generator.backfill_shorts)
    render = inspect.getsource(renderer.render_shorts_only)

    assert "if not segment or not scene_manifest or existing:" in backfill
    assert "if not shorts_scenes or already:" in render
    assert backfill.count("return False") >= 3


def test_the_render_branches_on_the_borrowed_file_type():
    """_borrowable_still returns a still most of the time, but falls back
    to an .mp4 clip when a video was sourced entirely from footage - which
    is exactly what these eight were.

    _render_clip puts `-loop 1` on its input and ffmpeg answers an .mp4
    with "Option loop not found". That cost 257 assemblies over two days
    on the long-form path; the first version of this backfill reproduced
    it on 2026-09-11 by calling _render_clip unconditionally."""
    source = inspect.getsource(renderer.render_shorts_only)

    assert 'visual.suffix.lower() == ".mp4"' in source
    assert "_render_video_clip(" in source
    assert "_render_clip(" in source, "stills still take the image path"
