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
    into YouTube's own bottom-right duration-badge region. A short text
    stays centered (nothing to clamp); a wide one must be shifted left."""
    from io import BytesIO

    from PIL import Image

    from services.thumbnail_gen.generator import RIGHT_SAFE_MARGIN, THUMBNAIL_SIZE, burn_text

    base_bytes = _blank_png()
    result = burn_text(base_bytes, "A REALLY VERY LONG THUMBNAIL HEADLINE TEXT")
    img = Image.open(BytesIO(result)).convert("RGB")
    # Sample the bottom-right corner region YouTube's duration badge
    # occupies - it should read as the (untouched) background, not text.
    corner = img.crop((THUMBNAIL_SIZE[0] - RIGHT_SAFE_MARGIN, THUMBNAIL_SIZE[1] - 50, THUMBNAIL_SIZE[0], THUMBNAIL_SIZE[1]))
    colors = corner.getcolors(maxcolors=100000)
    # White (text fill) and black (stroke) should not appear in this corner.
    assert colors is not None
    for count, color in colors:
        assert color not in ((255, 255, 255), (0, 0, 0)) or count < 5  # allow a few anti-aliased edge pixels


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
