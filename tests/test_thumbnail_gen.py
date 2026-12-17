from pathlib import Path

import pytest


def _font_rendering_available() -> bool:
    try:
        from services.thumbnail_gen.generator import FONT_PATH
    except ImportError:
        return False
    return Path(FONT_PATH).exists()


def test_thumbnail_schema_shape():
    from services.thumbnail_gen.generator import THUMBNAIL_SCHEMA

    assert set(THUMBNAIL_SCHEMA["required"]) == {"thumbnail_text", "image_prompt"}
    assert THUMBNAIL_SCHEMA["additionalProperties"] is False


def test_system_prompt_has_thumbnail_rules():
    from services.thumbnail_gen.generator import _system_prompt

    prompt = _system_prompt("mind_patterns")
    assert "2-4 words" in prompt
    assert "ALL CAPS" in prompt


@pytest.mark.skipif(not _font_rendering_available(), reason="DejaVu font not available in this environment (present in the Docker image, not this host)")
def test_burn_text_produces_a_correctly_sized_jpeg():
    from io import BytesIO

    from PIL import Image

    from services.thumbnail_gen.generator import THUMBNAIL_SIZE, burn_text

    base = Image.new("RGB", (800, 450), color=(30, 60, 90))
    buf = BytesIO()
    base.save(buf, format="PNG")

    result = burn_text(buf.getvalue(), "SHOCKING TRUTH", (196, 30, 30))

    out_img = Image.open(BytesIO(result))
    assert out_img.size == THUMBNAIL_SIZE
    assert out_img.format == "JPEG"


@pytest.mark.skipif(not _font_rendering_available(), reason="DejaVu font not available in this environment (present in the Docker image, not this host)")
def test_burn_text_keeps_clear_of_the_duration_badge_corner():
    """Found live: a wide, perfectly-centered text's right edge reached
    into YouTube's own bottom-right duration-badge region. Since 272608f
    the text sits bottom-left in an accent-color box; for any text that fits
    in two lines at MIN_FONT_SIZE, nothing it draws - text or box - may
    reach that corner (longer text: backlog B-9)."""
    from io import BytesIO

    from PIL import Image

    from services.thumbnail_gen.generator import THUMBNAIL_SIZE, burn_text

    background = (30, 60, 90)  # _blank_png's fill
    accent = (196, 30, 30)
    result = burn_text(_blank_png(), "A REALLY VERY LONG THUMBNAIL HEADLINE TEXT", accent)
    img = Image.open(BytesIO(result)).convert("RGB")
    # The bottom-right region YouTube's duration badge occupies.
    corner = img.crop((THUMBNAIL_SIZE[0] - BADGE_REGION[0], THUMBNAIL_SIZE[1] - BADGE_REGION[1], THUMBNAIL_SIZE[0], THUMBNAIL_SIZE[1]))
    colors = corner.getcolors(maxcolors=100000)
    assert colors is not None
    # Every pixel there is still the background (JPEG noise aside): no white
    # text, no black, and no accent box.
    for _count, color in colors:
        assert all(abs(c - b) <= JPEG_TOLERANCE for c, b in zip(color, background)), color


# YouTube's duration badge region (width, height) in a 1280x720 thumbnail -
# the 200 px width the old RIGHT_SAFE_MARGIN reserved for it. 100 px tall so
# it overlaps the band the text box is drawn in (its bottom edge sits
# BOTTOM_MARGIN = 60 px up): a 50 px band could never see the box at all.
BADGE_REGION = (200, 100)
JPEG_TOLERANCE = 12


def _blank_png() -> bytes:
    from io import BytesIO

    from PIL import Image
    base = Image.new("RGB", (800, 450), color=(30, 60, 90))
    buf = BytesIO()
    base.save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.skipif(not _font_rendering_available(), reason="DejaVu font not available in this environment (present in the Docker image, not this host)")
def test_burn_text_shrinks_long_text_to_fit():
    from io import BytesIO

    from PIL import Image

    from services.thumbnail_gen.generator import MIN_FONT_SIZE, THUMBNAIL_SIZE, _fit_font

    base = Image.new("RGB", THUMBNAIL_SIZE, color="white")
    draw = __import__("PIL.ImageDraw", fromlist=["ImageDraw"]).Draw(base)

    long_text = "A VERY LONG THUMBNAIL TEXT THAT SHOULD SHRINK"
    font = _fit_font(draw, long_text, int(THUMBNAIL_SIZE[0] * 0.9))
    bbox = draw.textbbox((0, 0), long_text, font=font, stroke_width=8)
    assert bbox[2] - bbox[0] <= THUMBNAIL_SIZE[0] * 0.9 or font.size == MIN_FONT_SIZE


@pytest.mark.skipif(not _font_rendering_available(), reason="DejaVu font not available in this environment (present in the Docker image, not this host)")
def test_a_wrapped_layout_is_sized_by_its_widest_line_not_its_longest():
    """Review B-1 L-2: the font was fitted to the line with more characters,
    so a short line of wide glyphs could overflow the width it was fitted to."""
    from PIL import Image, ImageDraw

    from services.thumbnail_gen.generator import THUMBNAIL_SIZE, _layout_text

    draw = ImageDraw.Draw(Image.new("RGB", THUMBNAIL_SIZE))
    max_width = 912
    text, font = _layout_text(draw, "W" * 20 + " " + "I" * 40, max_width)

    assert "\n" in text
    bbox = draw.multiline_textbbox((0, 0), text, font=font)
    assert bbox[2] - bbox[0] <= max_width


# --- Spec 0023, AC-10: a video made before the deploy keeps its one thumbnail -------------------

from tests.test_thumbnail_frame_fallback import _clip, needs_ffmpeg, wired  # noqa: E402,F401 - the fixture


@needs_ffmpeg
async def test_a_video_without_a_thumbnail_concept_gets_one_thumbnail(wired, monkeypatch):
    from services.thumbnail_gen import generator as thumb
    from shared.config import settings

    monkeypatch.setattr(settings, "kie_api_key", "")
    wired.video.thumbnail_concept = None
    _clip(wired.dir / "scene_0.mp4")

    async def no_variants(*a, **k):
        raise AssertionError("a video without a concept never gets a spec 0025 thumbnail")

    monkeypatch.setattr(thumb, "make_thumbnail", no_variants)
    await thumb.run_thumbnail_gen()
    assert wired.video.thumbnail_path == f"{wired.video.id}/thumbnail.jpg"
    assert getattr(wired.video, "thumbnail_variants", None) is None
