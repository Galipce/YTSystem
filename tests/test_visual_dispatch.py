"""The renderer must pick its ffmpeg path from the file, not from a label.

"reused_still" was added to the manifest for borrowed visuals, including
when the borrowed file was a clip. The renderer branched on
source == "pixabay_video", so every other label - including that one -
took the still path and passed `-loop 1` to a video. ffmpeg answered
"Option loop not found" and the job died.

257 assemblies failed that way over two days while 11 videos sat in
ASSETS_READY waiting behind them, and the only symptom visible from
outside was that no video ever appeared.
"""

import inspect

from services.assembler.renderer import run_assembler


def _source() -> str:
    return inspect.getsource(run_assembler)


def test_the_branch_reads_the_file_extension():
    source = _source()

    assert 'visual_path.suffix.lower() == ".mp4"' in source


def test_the_source_label_no_longer_decides_the_ffmpeg_path():
    """A label is metadata and gains new values over time; a file
    extension is what ffmpeg actually cares about."""
    source = _source()

    assert 'scene["source"] == "pixabay_video"' not in source


def test_both_render_paths_are_still_reachable():
    source = _source()

    assert "_render_video_clip(" in source
    assert "_render_clip(" in source


def test_asset_gen_labels_a_borrowed_clip_as_a_clip():
    """Even with the renderer fixed, calling a clip a still would make
    ai_visual_ratio and any future consumer read the manifest wrongly."""
    from services.asset_gen.generator import run_asset_gen

    source = inspect.getsource(run_asset_gen)

    assert '"reused_clip" if borrowed.suffix == ".mp4" else "reused_still"' in source
