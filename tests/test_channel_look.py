"""Spec 0019, AC-2 and AC-3 — each channel's thumbnails and on-screen style follow its own look
(config/channels/<slug>/look.yaml); the two channels' looks differ; a look changes with an edit
to that file, not a code change."""

import shutil
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from services.assembler import renderer as R
from services.thumbnail_gen.generator import BOTTOM_MARGIN, LEFT_MARGIN, THUMBNAIL_SIZE, burn_text
from shared import look as L

MP = L.load_look("mind_patterns")
DL = L.load_look("delta_ledger")


def _grey() -> bytes:
    out = BytesIO()
    Image.new("RGB", (640, 360), (128, 128, 128)).save(out, format="PNG")
    return out.getvalue()


def _pixel(jpeg: bytes, x: int, y: int) -> tuple[int, int, int]:
    return Image.open(BytesIO(jpeg)).convert("RGB").getpixel((x, y))


def _close(a, b, tol=40) -> bool:
    return all(abs(p - q) <= tol for p, q in zip(a, b))


def _rgb(hex_colour: str) -> tuple[int, int, int]:
    h = hex_colour.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


# --- AC-2: thumbnails --------------------------------------------------------------------------

def test_thumbnail_follows_the_channel_look():
    w, h = THUMBNAIL_SIZE
    mp = burn_text(_grey(), "SUNK COST", look=MP.thumbnail)
    dl = burn_text(_grey(), "THE CHIP GLUT", look=DL.thumbnail)

    # Mind Patterns: the box sits bottom-left in its colour; the top edge is the background.
    assert _close(_pixel(mp, LEFT_MARGIN + 4, h - BOTTOM_MARGIN - 4), _rgb(MP.thumbnail.box))
    assert _close(_pixel(mp, w // 2, 4), (128, 128, 128))
    # Delta Ledger: a full-width band along the top in its colour; the bottom-left is background.
    assert _close(_pixel(dl, 4, 4), _rgb(DL.thumbnail.box))
    assert _close(_pixel(dl, w - 4, 4), _rgb(DL.thumbnail.box))
    assert _close(_pixel(dl, LEFT_MARGIN + 4, h - BOTTOM_MARGIN - 4), (128, 128, 128))
    # Both stay clear of YouTube's duration badge (bottom-right).
    for img in (mp, dl):
        assert _close(_pixel(img, w - 20, h - 20), (128, 128, 128))


def test_the_two_looks_differ():
    assert MP.thumbnail.box != DL.thumbnail.box
    assert MP.thumbnail.layout != DL.thumbnail.layout
    assert (MP.video.font, MP.video.text) != (DL.video.font, DL.video.text)
    assert MP.video.hook_position != DL.video.hook_position
    # The owner kept one animated subscribe reminder for both (2026-12-11): the only shared element,
    # and the audit names it.
    assert L.shared_look(MP, DL) == [("on-screen style", "same subscribe reminder")]


def test_a_look_edit_needs_no_code(tmp_path):
    src = Path(L.ROOT) / "config" / "channels" / "delta_ledger" / "look.yaml"
    target = tmp_path / "config" / "channels" / "x"
    target.mkdir(parents=True)
    text = src.read_text(encoding="utf-8").replace('box: "#0B1F3A"\n  text: "#F2B705"', 'box: "#1A7F37"\n  text: "#FFFFFF"', 1)
    (target / "look.yaml").write_text(text, encoding="utf-8")

    edited = L.load_look("x", tmp_path)
    assert edited.thumbnail.box == "#1A7F37"
    jpeg = burn_text(_grey(), "NEW LOOK", look=edited.thumbnail)
    assert _close(_pixel(jpeg, 4, 4), (0x1A, 0x7F, 0x37))


def test_a_broken_look_is_refused(tmp_path):
    with pytest.raises(RuntimeError, match="missing from this image"):
        L.load_look("mind_patterns", tmp_path / "nowhere")
    (tmp_path / "config" / "channels" / "x").mkdir(parents=True)
    with pytest.raises(FileNotFoundError):
        L.load_look("x", tmp_path)
    src = Path(L.ROOT) / "config" / "channels" / "mind_patterns" / "look.yaml"
    for old, new, match in (("layout: bottom_left_box", "layout: diagonal", "layout"),
                            ("font: dejavu-sans-bold", "font: comic-sans", "font"),
                            ('box: "#C41E1E"', 'box: "red"', "colour")):
        (tmp_path / "config" / "channels" / "x" / "look.yaml").write_text(
            src.read_text(encoding="utf-8").replace(old, new, 1), encoding="utf-8")
        with pytest.raises(ValueError, match=match):
            L.load_look("x", tmp_path)


# --- AC-3: on-screen style, long-form and Short ----------------------------------------------

@pytest.mark.parametrize("width", [R.LONG_WIDTH, R.SHORTS_WIDTH])
def test_hook_text_and_reminder_follow_the_look(width):
    token = R._LOOK.set(DL.video)
    try:
        dl = R._hook_drawtext("Why chips got cheap", width)
        assert DL.video.font_path in dl and "fontcolor=0xF2B705" in dl and "boxcolor=0x0B1F3A@0.85" in dl
        assert "y=h*0.12" in dl
    finally:
        R._LOOK.reset(token)
    token = R._LOOK.set(MP.video)
    try:
        mp = R._hook_drawtext("Why losing hurts twice", width)
        assert MP.video.font_path in mp and "fontcolor=0xFFFFFF" in mp and "y=h*0.72" in mp
        assert R._reminder_clip_path() == R.ROOT / "assets" / "cta.mp4"
    finally:
        R._LOOK.reset(token)
    assert mp != dl


async def test_card_reminder_draws_text(tmp_path, monkeypatch):
    calls = []

    async def fake_run(cmd):
        calls.append(cmd)

    monkeypatch.setattr(R, "_run", fake_run)
    card = L.VideoLook("dejavu-serif-bold", "#F2B705", "#0B1F3A", 0.85, "upper", None, "Subscribe for the next entry")
    token = R._LOOK.set(card)
    try:
        assert R._reminder_ready()
        await R._overlay_cta(tmp_path / "in.mp4", tmp_path / "out.mp4", 30.0, 38.0)
    finally:
        R._LOOK.reset(token)
    cmd = calls[0]
    graph = cmd[cmd.index("-filter_complex") + 1]
    assert "drawtext" in graph and "Subscribe for the next entry" in graph
    assert "between(t,30.0,38.0)" in graph
    assert "chromakey" not in graph and str(R.CTA_PATH) not in cmd  # no keyed clip for a card look


async def test_clip_reminder_keys_the_channel_clip(tmp_path, monkeypatch):
    calls = []

    async def fake_run(cmd):
        calls.append(cmd)

    monkeypatch.setattr(R, "_run", fake_run)
    token = R._LOOK.set(MP.video)
    try:
        await R._overlay_cta(tmp_path / "in.mp4", tmp_path / "out.mp4", 30.0, 38.0)
    finally:
        R._LOOK.reset(token)
    cmd = calls[0]
    assert "chromakey" in cmd[cmd.index("-filter_complex") + 1]
    assert str(R.ROOT / "assets" / "cta.mp4") in cmd


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
async def test_the_drawtext_filters_are_valid_ffmpeg(tmp_path):
    """The look's colours and fonts make a filter ffmpeg accepts - one frame each."""
    import asyncio

    for look in (MP.video, DL.video):
        token = R._LOOK.set(look)
        try:
            graph = "color=c=gray:s=320x240:d=0.1" + R._hook_drawtext("Hook text", 320)
        finally:
            R._LOOK.reset(token)
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", graph, "-frames:v", "1", "-f", "null", "-",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        _, err = await proc.communicate()
        assert proc.returncode == 0, err.decode()


# --- Spec 0023, AC-5: each channel its own thumbnail style -----------------------------------

def test_each_channel_has_its_own_thumbnail_styles():
    assert MP.thumbnail.styles == ("symbolic-figure", "symbolic-object", "symbolic-scene")
    assert DL.thumbnail.styles == ("editorial-subject", "big-number", "rise-fall-chart", "claim-vs-reality")
    assert not set(MP.thumbnail.styles) & set(DL.thumbnail.styles)
    assert "non-photographic" in MP.thumbnail.image_style
    assert "never a photograph" in DL.thumbnail.image_style
    assert not set(MP.thumbnail.layouts) & set(DL.thumbnail.layouts)
    assert len(MP.thumbnail.layouts) == len(DL.thumbnail.layouts) == 3
    assert MP.thumbnail.accent != DL.thumbnail.accent and MP.thumbnail.hook_font != DL.thumbnail.hook_font


def test_the_audit_flags_a_shared_thumbnail_style(tmp_path):
    for slug in ("mind_patterns", "delta_ledger"):
        target = tmp_path / "config" / "channels" / slug
        target.mkdir(parents=True)
        shutil.copy(Path(L.ROOT) / "config" / "channels" / slug / "look.yaml", target / "look.yaml")
    path = tmp_path / "config" / "channels" / "delta_ledger" / "look.yaml"
    text = path.read_text(encoding="utf-8").replace("styles: [editorial-subject,", "styles: [symbolic-scene,", 1)
    path.write_text(text, encoding="utf-8")
    shared = L.shared_look(L.load_look("mind_patterns", tmp_path), L.load_look("delta_ledger", tmp_path))
    assert ("thumbnail system", "same thumbnail style symbolic-scene") in shared

    mp_style = MP.thumbnail.image_style
    text = path.read_text(encoding="utf-8")
    start = text.index("  image_style: >-")
    end = text.index("video:")
    path.write_text(text[:start] + f"  image_style: \"{mp_style}\"\n" + text[end:], encoding="utf-8")
    shared = L.shared_look(L.load_look("mind_patterns", tmp_path), L.load_look("delta_ledger", tmp_path))
    assert ("thumbnail system", "same focal-image style") in shared


def test_a_look_without_the_thumbnail_system_is_refused(tmp_path):
    (tmp_path / "config" / "channels" / "x").mkdir(parents=True)
    src = (Path(L.ROOT) / "config" / "channels" / "mind_patterns" / "look.yaml").read_text(encoding="utf-8")
    for old, new, match in (("styles: [symbolic-figure, symbolic-object, symbolic-scene]", "styles: []", "styles"),
                            ("layouts: [left_stack, right_stack, center_low]", "layouts: [left_stack, left_stack, center_low]", "layouts"),
                            ("layouts: [left_stack, right_stack, center_low]", "layouts: [left_stack, center_low]", "layouts"),
                            ("\n  hook_font: archivo-black\n", "\n  hook_font: impact\n", "font"),
                            ('accent: "#FFC23D"', 'accent: "gold"', "colour")):
        (tmp_path / "config" / "channels" / "x" / "look.yaml").write_text(src.replace(old, new, 1), encoding="utf-8")
        with pytest.raises(ValueError, match=match):
            L.load_look("x", tmp_path)


# --- Spec 0025, CB-2 / PB-1: five designs per channel, the two experiments its own ---------------

def test_five_designs_per_channel():
    assert MP.thumbnail.designs == ("left_stack", "right_stack", "center_low", "big_word", "full_illustration")
    assert DL.thumbnail.designs == ("top_banner", "left_block", "split", "big_number", "before_after")
    for look in (MP, DL):
        assert len(set(look.thumbnail.designs)) == 5
        assert set(look.thumbnail.experiments) <= set(L.EXPERIMENT_DESIGNS)
        assert not set(look.thumbnail.layouts) & set(L.EXPERIMENT_DESIGNS)


def test_experiments_not_shared(tmp_path):
    assert not set(MP.thumbnail.experiments) & set(DL.thumbnail.experiments)
    assert not [d for i, d in L.shared_look(MP, DL) if "experimental" in d]
    for slug in ("mind_patterns", "delta_ledger"):
        target = tmp_path / "config" / "channels" / slug
        target.mkdir(parents=True)
        shutil.copy(Path(L.ROOT) / "config" / "channels" / slug / "look.yaml", target / "look.yaml")
    path = tmp_path / "config" / "channels" / "delta_ledger" / "look.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("experiments: [big_number,", "experiments: [big_word,", 1),
                    encoding="utf-8")
    shared = L.shared_look(L.load_look("mind_patterns", tmp_path), L.load_look("delta_ledger", tmp_path))
    assert ("thumbnail system", "same experimental design big_word") in shared


def test_a_look_with_wrong_experiments_is_refused(tmp_path):
    (tmp_path / "config" / "channels" / "x").mkdir(parents=True)
    src = (Path(L.ROOT) / "config" / "channels" / "mind_patterns" / "look.yaml").read_text(encoding="utf-8")
    old = "experiments: [big_word, full_illustration]"
    for new in ("experiments: [big_word]", "experiments: [big_word, big_word]",
                "experiments: [big_word, left_block]", "experiments: []"):
        (tmp_path / "config" / "channels" / "x" / "look.yaml").write_text(src.replace(old, new, 1), encoding="utf-8")
        with pytest.raises(ValueError, match="experiments"):
            L.load_look("x", tmp_path)
    # an experimental design is never accepted as one of the three 0023 layouts
    bad = src.replace("layouts: [left_stack, right_stack, center_low]", "layouts: [left_stack, right_stack, big_word]", 1)
    (tmp_path / "config" / "channels" / "x" / "look.yaml").write_text(bad, encoding="utf-8")
    with pytest.raises(ValueError, match="layouts"):
        L.load_look("x", tmp_path)
