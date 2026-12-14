"""Spec 0023 — thumbnail composition (AC-2: 1280x720, nothing in the duration corner; AC-5:
each channel's own look; requirement 4: the hook is set by the system, accent word coloured)."""

from io import BytesIO

import pytest
from PIL import Image, ImageDraw

from shared import look as L
from shared import thumbnail_render as R

CHANNELS = ("mind_patterns", "delta_ledger")
FALLBACKS = [
    R.Fallback("shape"),
    R.Fallback("number", number="$4B"),
    R.Fallback("chart", direction="up"),
    R.Fallback("chart", direction="down"),
    R.Fallback("split", left="AI SAVES", right="JOBS GONE"),
    R.Fallback("word", left="LABEL"),
]


def solid(colour=(30, 160, 70), size=(1600, 900)) -> bytes:
    out = BytesIO()
    Image.new("RGB", size, colour).save(out, format="PNG")
    return out.getvalue()


def cases():
    for slug in CHANNELS:
        look = L.load_look(slug).thumbnail
        for layout in look.layouts:
            yield slug, look, layout


def _near(a, b, tol=24):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


@pytest.mark.parametrize("slug,look,layout", list(cases()))
def test_a_variant_is_1280x720_and_leaves_the_duration_corner_empty(slug, look, layout):
    focal_colour = (30, 160, 70)
    rendered = R.render_variant(look, layout, "Already OPEN", "OPEN", focal=solid(focal_colour))
    img = Image.open(BytesIO(rendered.data))
    assert img.size == (1280, 720) and img.format == "JPEG"
    assert rendered.boxes, "the hook is drawn"
    assert not [b for b in rendered.boxes if R.overlaps_duration_zone(b)]
    # Only the focal image or the background shows in the corner - no type, panel or shape.
    background = R._rgb(look.background)
    x0, y0, x1, y1 = R.DURATION_ZONE
    for x in range(x0 + 4, x1, 23):
        for y in range(y0 + 4, y1, 17):
            px = img.getpixel((x, y))
            assert _near(px, focal_colour) or _near(px, background), (slug, layout, (x, y), px)


@pytest.mark.parametrize("fallback", FALLBACKS, ids=lambda f: f"{f.kind}-{f.direction}")
@pytest.mark.parametrize("slug,look,layout", list(cases()))
def test_fallback_compositions_keep_the_corner_empty(slug, look, layout, fallback):
    rendered = R.render_variant(look, layout, "Half GONE", "GONE", fallback=fallback)
    assert Image.open(BytesIO(rendered.data)).size == (1280, 720)
    assert not [b for b in rendered.boxes if R.overlaps_duration_zone(b)]
    img = Image.open(BytesIO(rendered.data))
    background = R._rgb(look.background)
    x0, y0, x1, y1 = R.DURATION_ZONE
    for x in range(x0 + 4, x1, 23):
        for y in range(y0 + 4, y1, 17):
            assert _near(img.getpixel((x, y)), background), (slug, layout, fallback, (x, y))


def test_the_accent_word_is_drawn_in_the_accent_colour():
    look = L.load_look("mind_patterns").thumbnail
    with_accent = Image.open(BytesIO(R.render_variant(look, "left_stack", "Time LIES", "LIES").data))
    without = Image.open(BytesIO(R.render_variant(look, "left_stack", "Time LIES", "TIME").data))
    accent = R._rgb(look.accent)

    def accent_pixels(img):
        return sum(1 for x in range(0, 500, 3) for y in range(0, 720, 3) if _near(img.getpixel((x, y)), accent, 30))

    assert accent_pixels(with_accent) > 50 and accent_pixels(without) > 50
    # the accent moves with the word: the two renders differ in where the accent colour sits
    assert with_accent.tobytes() != without.tobytes()


def test_the_hook_uses_the_channel_display_face():
    mp, dl = L.load_look("mind_patterns").thumbnail, L.load_look("delta_ledger").thumbnail
    assert mp.hook_font_path.endswith("ArchivoBlack-Regular.ttf")
    assert dl.hook_font_path.endswith("AlfaSlabOne-Regular.ttf")
    from pathlib import Path

    for path in (mp.hook_font_path, dl.hook_font_path):
        assert Path(path).is_file()
        assert (Path(path).parent / {"ArchivoBlack-Regular.ttf": "OFL-archivoblack.txt",
                                     "AlfaSlabOne-Regular.ttf": "OFL-alfaslabone.txt"}[Path(path).name]).is_file()


def test_a_long_word_still_fits_its_box():
    look = L.load_look("delta_ledger").thumbnail
    rendered = R.render_variant(look, "top_banner", "UNPRECEDENTEDLY", "UNPRECEDENTEDLY")
    [hook_box] = [b for b in rendered.boxes if b[1] < 210 and b[3] <= 210 and b != (0, 0, 1280, 210)]
    assert hook_box[2] <= 1280 - R.MARGIN + 8


def test_an_unknown_layout_is_refused():
    with pytest.raises(ValueError):
        R.render_variant(L.load_look("mind_patterns").thumbnail, "bottom_left_box", "A", "A")


def test_the_thumbnail_image_carries_the_fonts():
    # Known trap: an image copies only what its Dockerfile names, while tests see the whole repo.
    from pathlib import Path

    dockerfile = (Path(L.ROOT) / "services" / "thumbnail_gen" / "Dockerfile").read_text(encoding="utf-8")
    assert "COPY assets/fonts/ ./assets/fonts/" in dockerfile


def _hook_bounds(layout: str, hook: str, accent: str):
    """The hook's drawn bounds in its layout."""
    look = L.load_look("mind_patterns" if layout == "center_low" else "delta_ledger").thumbnail
    g = R.LAYOUT_GEOMETRY[layout]
    img = Image.new("RGB", R.SIZE)
    box = R.draw_hook(ImageDraw.Draw(img), hook, accent, look, g["hook"], stacked=g["stacked"], align=g["align"])
    return box


def test_the_wide_layouts_set_the_hook_big_enough_to_read_on_a_phone():
    """Owner at the AC-11 samples (fix-3): the centre and banner hooks were too small (font 70 and
    52 before; 94 and 100 now)."""
    x0, y0, x1, y1 = _hook_bounds("center_low", "Three Honest Questions", "Honest")
    assert y1 - y0 >= 150  # two big lines, not one squeezed line
    x0, y0, x1, y1 = _hook_bounds("top_banner", "Hired Back Again", "Back")
    box = R.LAYOUT_GEOMETRY["top_banner"]["hook"]
    assert x1 - x0 >= 0.9 * (box[2] - box[0])  # one line across the banner, not two short ones



@pytest.mark.parametrize("layout", L.load_look("mind_patterns").thumbnail.layouts)
def test_the_word_fallback_never_touches_the_hook(layout):
    """fix-3 preview: in center_low the word was set over the hook (the word fallback is
    Mind Patterns' only; its layouts have no panel under the hook)."""
    look = L.load_look("mind_patterns").thumbnail
    r = R.render_variant(look, layout, "Three HONEST Questions", "HONEST", None, R.Fallback("word", left="HONEST"))
    *art, hook = r.boxes
    for box in art:
        assert not (box[0] < hook[2] and box[2] > hook[0] and box[1] < hook[3] and box[3] > hook[1]), (layout, box, hook)
