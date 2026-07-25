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

    prompt = _system_prompt()
    assert "1-3 words" in prompt
    assert "ALL CAPS" in prompt


@pytest.mark.skipif(not _font_rendering_available(), reason="DejaVu font not available in this environment (present in the Docker image, not this host)")
def test_burn_text_produces_a_correctly_sized_jpeg():
    from io import BytesIO

    from PIL import Image

    from services.thumbnail_gen.generator import THUMBNAIL_SIZE, burn_text

    base = Image.new("RGB", (800, 450), color=(30, 60, 90))
    buf = BytesIO()
    base.save(buf, format="PNG")

    result = burn_text(buf.getvalue(), "SHOCKING TRUTH")

    out_img = Image.open(BytesIO(result))
    assert out_img.size == THUMBNAIL_SIZE
    assert out_img.format == "JPEG"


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
