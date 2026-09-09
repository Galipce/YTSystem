"""A missing Shorts cut must not destroy the long-form render.

The Shorts clips are built from the manifest's `shorts.scenes`. When
that list is empty the loop produces no clips, and _concat on an empty
list writes a zero-byte ffmpeg filelist - which ffmpeg rejects with
"Invalid data found when processing input". The exception took down the
whole assemble_video job, discarding the long-form render completed
moments earlier in the same call.

Found live 2026-09-09 on a video whose manifest carried 30 long-form
scenes and an empty shorts.scenes. It had been re-rendering and dying
for hours - still ASSETS_READY with video_path null - because every
retry repeated the same 30-scene render before hitting the same empty
list. Shorts are deprioritised on this project anyway; a video without
one is a video, not a failure.
"""

import inspect

from services.assembler import renderer


def test_the_module_can_reach_its_logger():
    """The warning added with this guard referenced a logger the module
    did not have. Three separate fixes today added a call to a name that
    was never imported; this pins the one in this module."""
    assert hasattr(renderer, "logger")


def test_the_concat_is_skipped_when_there_are_no_shorts_clips():
    source = inspect.getsource(renderer)

    guard = source.index("shorts_path = None")
    concat = source.index("await _concat(shorts_clip_paths", guard)
    if_line = source.index("if shorts_clip_paths:", guard)

    assert guard < if_line < concat, "the empty list must never reach _concat"


def test_a_video_without_shorts_still_records_its_long_form_path():
    source = inspect.getsource(renderer)

    assert 'fresh_video.video_path = f"{video_id}/video.mp4"' in source, (
        "the long-form result is recorded regardless"
    )
    assert 'fresh_video.shorts_video_path = f"{video_id}/shorts.mp4" if shorts_path else None' in source, (
        "shorts_video_path must be null rather than pointing at a file never written"
    )


def test_the_transition_reason_says_which_happened():
    """A reviewer reading the history should see why there is no Shorts
    cut, rather than a claim that one was rendered."""
    source = inspect.getsource(renderer)

    assert "no shorts cut (manifest had none)" in source
    assert "shorts clip rendered" in source


def test_the_long_form_render_happens_before_any_shorts_work():
    """Ordering is what makes the guard worth having: if the Shorts step
    ran first, an empty list would cost nothing. It runs after a render
    measured in tens of minutes."""
    source = inspect.getsource(renderer)

    long_form = source.index("await _concat(clip_paths")
    shorts = source.index("shorts_clip_paths = []")

    assert long_form < shorts
