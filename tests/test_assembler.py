from pathlib import Path

import pytest

from services.assembler.renderer import (
    CTA_CHROMA_COLOR,
    CTA_OVERLAY_END,
    CTA_OVERLAY_START,
    CTA_PATH,
    FPS,
    HOOK_OVERLAY_SECONDS,
    LONG_HEIGHT,
    LONG_WIDTH,
    LOUDNORM_TARGET_I,
    LOUDNORM_TARGET_LRA,
    LOUDNORM_TARGET_TP,
    MAX_ZOOM,
    SHORTS_HEIGHT,
    SHORTS_WIDTH,
    ZOOM_RATE,
    _concat,
    _escape_drawtext,
    _normalize_loudness,
    _wrap_hook_text,
)



def _assert_ffmpeg_invocation(cmd):
    """Renders run under `nice` so batch work yields the CPU to the 24/7
    livestream sharing this VPS, and with a thread cap - so the command
    no longer starts with "ffmpeg". Assert the shape that actually
    matters instead of the literal first token."""
    assert "ffmpeg" in cmd, cmd
    ffmpeg_at = cmd.index("ffmpeg")
    if ffmpeg_at:
        assert cmd[:ffmpeg_at] == ["nice", "-n", cmd[2]], cmd[:ffmpeg_at]
    assert "-threads" in cmd, "the per-render thread cap must survive"


def test_dimensions_and_rates_are_sane():
    assert LONG_WIDTH > LONG_HEIGHT  # 16:9 landscape
    assert SHORTS_HEIGHT > SHORTS_WIDTH  # 9:16 portrait
    assert FPS > 0
    assert 0 < ZOOM_RATE < 1
    assert MAX_ZOOM > 1
    assert HOOK_OVERLAY_SECONDS > 0


def test_loudnorm_targets_a_competitive_youtube_loudness():
    # VidPulse's first real analysis measured this channel's audio at
    # -22.91 LUFS - notably quieter than a competitive target. -14 LUFS
    # is the standard "loud but not clipping" streaming target.
    assert LOUDNORM_TARGET_I == -14.0
    assert LOUDNORM_TARGET_TP < 0  # true peak headroom, never 0 or positive
    assert LOUDNORM_TARGET_LRA > 0


@pytest.mark.asyncio
async def test_normalize_loudness_calls_ffmpeg_with_loudnorm_filter(tmp_path, monkeypatch):
    calls = []

    async def fake_run(cmd):
        calls.append(cmd)

    monkeypatch.setattr("services.assembler.renderer._run", fake_run)

    in_path = tmp_path / "video_raw.mp4"
    out_path = tmp_path / "video.mp4"
    await _normalize_loudness(in_path, out_path)

    assert len(calls) == 1
    cmd = calls[0]
    _assert_ffmpeg_invocation(cmd)
    assert str(in_path) in cmd
    assert str(out_path) in cmd
    af_index = cmd.index("-af")
    assert "loudnorm" in cmd[af_index + 1]
    assert "-c:v" in cmd and cmd[cmd.index("-c:v") + 1] == "copy"


def test_cta_path_points_at_the_shared_asset():
    assert CTA_PATH.name == "cta.mp4"
    assert CTA_PATH.parent.name == "assets"


def test_cta_overlay_window_matches_clip_runtime():
    # assets/cta.mp4 is ~8.03s - the overlay window should match so the
    # graphic doesn't freeze on its last frame or cut off early.
    assert CTA_OVERLAY_END - CTA_OVERLAY_START == pytest.approx(8.0)
    assert CTA_CHROMA_COLOR.startswith("0x")


def test_escape_drawtext_escapes_reserved_chars():
    escaped = _escape_drawtext("Time: 5:00pm, it's 'now' (100%)")
    # apostrophes become a typographic quote (U+2019), not a backslash escape
    # - see _escape_drawtext's docstring for why
    assert escaped == "Time\\: 5\\:00pm, it’s ’now’ (100\\%)"


def test_wrap_hook_text_breaks_long_title_into_lines():
    title = "The Baby Experiment That Explains How You Act in Relationships"
    wrapped = _wrap_hook_text(title, width=26)
    lines = wrapped.split("\n")
    assert len(lines) > 1
    assert all(len(line) <= 26 for line in lines)
    assert " ".join(lines) == title


@pytest.mark.asyncio
async def test_concat_writes_filelist(tmp_path, monkeypatch):
    calls = []

    async def fake_run(cmd):
        calls.append(cmd)

    monkeypatch.setattr("services.assembler.renderer._run", fake_run)

    clip_a = tmp_path / "clip_0.mp4"
    clip_b = tmp_path / "clip_1.mp4"
    clip_a.touch()
    clip_b.touch()
    out_path = tmp_path / "video.mp4"

    await _concat([clip_a, clip_b], out_path)

    filelist = tmp_path / "video_filelist.txt"
    content = filelist.read_text()
    assert f"file '{clip_a}'" in content
    assert f"file '{clip_b}'" in content
    assert len(calls) == 1
    _assert_ffmpeg_invocation(calls[0])


def test_every_libx264_pass_sets_an_explicit_preset():
    """ffmpeg defaults to "medium" when no preset is given. On this
    container's 2-core cap (which exists so the always-on livestream
    sharing the box keeps its CPU) that pushed a full-length render past
    arq's 95-minute job_timeout - the job died on TimeoutError at exactly
    5700s on 2026-08-29 and six videos piled up in ASSETS_READY behind it.

    Asserted against the source rather than a captured command because the
    expensive passes (CTA overlay, hook burn-in) are not the ones the
    command-capture tests above exercise."""
    import pathlib as _p

    src = (_p.Path(__file__).resolve().parents[1] / "services" / "assembler" / "renderer.py").read_text(
        encoding="utf-8"
    )
    encodes = src.count('"-c:v", "libx264"')
    with_preset = src.count('"-c:v", "libx264", "-preset"')
    assert encodes > 0, "expected libx264 passes to exist"
    assert with_preset == encodes, f"{encodes - with_preset} libx264 pass(es) fall back to ffmpeg's default"
