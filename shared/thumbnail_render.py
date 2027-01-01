"""Thumbnail variant composition (spec 0023, requirements 2-4 and 7).

Pillow sets everything: the focal image is cover-cropped into its area, the hook is set in the
channel's display face (`look.yaml` hook_font) with the accent word in the accent colour, and
each channel has three layouts of its own. Text is never drawn by an image model.

Nothing is ever placed in YouTube's duration-badge corner: every text block, panel and shape
stays outside DURATION_ZONE (bottom-right, x > 1020 and y > 600); only the background or the
focal image shows there.

Spec 0025 adds four experimental designs (render_variant with a name of EXPERIMENT_DESIGNS):
big_word (the accent word over most of the frame, one small symbolic shape, no focal image),
full_illustration (the focal image over the whole frame, no text), big_number (a number from the
script over most of the frame, a small focal image, a one-word label) and before_after (two
halves and an arrow: a faded grey claim half, an accent-coloured reality half, no focal image).

Fallback compositions (no generated image - the service failed, refused or the cap is reached):
Mind Patterns draws a symbolic shape; Delta Ledger draws a big number, a rising or falling chart,
or a claim-versus-reality split; a licensed photo is used as the focal image when there is one.
"""

from dataclasses import dataclass, field
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont, ImageOps

from shared.look import EXPERIMENT_DESIGNS, ThumbnailLook

SIZE = (1280, 720)
W, H = SIZE
DURATION_ZONE = (1020, 600, W, H)  # x0, y0, x1, y1 - YouTube's duration badge
MARGIN = 60
MAX_FONT = 220
BIG_FONT = 420  # spec 0025: big_word and big_number fill most of the frame (live CB-6 samples)
MIN_FONT = 48
JPEG_QUALITY = 90  # well under YouTube's 2 MB thumbnail limit at 1280x720

Box = tuple[int, int, int, int]


@dataclass
class Fallback:
    """What a variant without a generated image shows (requirement 7)."""

    kind: str  # "shape" | "number" | "chart" | "split" | "word"
    number: str = ""  # kind=number: the figure, e.g. "$4B" (must be in the script)
    direction: str = "down"  # kind=chart: "up" | "down"
    left: str = ""  # kind=split: the claim (short, in type); kind=word: the hook's accent word
    right: str = ""  # kind=split: the reality

    def texts(self) -> list[str]:
        return [t for t in (self.number, self.left, self.right) if t]


@dataclass
class Rendered:
    data: bytes
    boxes: list[Box] = field(default_factory=list)  # every text block, panel and shape drawn


def _rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _dark(rgb) -> bool:
    r, g, b = rgb
    return (0.299 * r + 0.587 * g + 0.114 * b) < 128


def overlaps_duration_zone(box: Box) -> bool:
    x0, y0, x1, y1 = box
    zx0, zy0, zx1, zy1 = DURATION_ZONE
    return x0 < zx1 and x1 > zx0 and y0 < zy1 and y1 > zy0


def _paste_cover(img: Image.Image, data: bytes, area: Box) -> None:
    x0, y0, x1, y1 = area
    focal = Image.open(BytesIO(data)).convert("RGB")
    img.paste(ImageOps.fit(focal, (x1 - x0, y1 - y0), method=Image.LANCZOS), (x0, y0))


def _lines(words: list[str], stacked: bool) -> list[list[str]]:
    if stacked or len(words) == 1:
        return [[w] for w in words] if stacked else [words]
    return [words]


def _measure(draw, lines, font, gap) -> tuple[int, int, list[int]]:
    space = draw.textlength(" ", font=font)
    widths = [int(sum(draw.textlength(w, font=font) for w in line) + space * (len(line) - 1)) for line in lines]
    ascent, descent = font.getmetrics()
    line_h = ascent + descent
    return max(widths), line_h * len(lines) + gap * (len(lines) - 1), widths


def _fit(draw, lines, font_path, box: Box, max_size: int = MAX_FONT):
    x0, y0, x1, y1 = box
    size = max_size
    while True:
        font = ImageFont.truetype(font_path, size)
        gap = size // 10
        width, height, widths = _measure(draw, lines, font, gap)
        if (width <= x1 - x0 and height <= y1 - y0) or size <= MIN_FONT:
            return font, gap, width, height, widths
        size -= 6


def draw_hook(draw, hook: str, accent_word: str, look: ThumbnailLook, box: Box, *, stacked: bool,
              align: str = "left", ink: str | None = None, boxes: list | None = None,
              max_size: int = MAX_FONT) -> Box:
    """Sets the hook inside `box`, the accent word in the accent colour; returns the drawn bounds.
    Two lines when one line would get too small (more than MAX words cannot reach here)."""
    words = hook.upper().split()
    accent = accent_word.upper().strip(".,!?;:\"'")
    lines = _lines(words, stacked)
    font, gap, width, height, widths = _fit(draw, lines, look.hook_font_path, box, max_size)
    if not stacked and len(words) > 1:
        # Two lines only when they set the hook bigger than one line does (sample run, fix-3).
        two = [words[: (len(words) + 1) // 2], words[(len(words) + 1) // 2:]]
        fit2 = _fit(draw, two, look.hook_font_path, box, max_size)
        if fit2[0].size > font.size:
            lines, (font, gap, width, height, widths) = two, fit2
    x0, y0, x1, y1 = box
    ink_rgb = _rgb(ink or look.ink)
    accent_rgb = _rgb(look.accent)
    stroke = max(2, font.size // 22)
    stroke_rgb = (0, 0, 0) if not _dark(ink_rgb) else (255, 255, 255)
    ascent, descent = font.getmetrics()
    line_h = ascent + descent
    top = y0 + ((y1 - y0) - height) // 2
    space = draw.textlength(" ", font=font)
    drawn = [x1, y1, x0, y0]
    for n, line in enumerate(lines):
        lw = widths[n]
        if align == "center":
            x = x0 + ((x1 - x0) - lw) // 2
        elif align == "right":
            x = x1 - lw
        else:
            x = x0
        y = top + n * (line_h + gap)
        for word in line:
            fill = accent_rgb if word.strip(".,!?;:\"'") == accent else ink_rgb
            draw.text((x, y), word, font=font, fill=fill, stroke_width=stroke, stroke_fill=stroke_rgb)
            bx = draw.textbbox((x, y), word, font=font, stroke_width=stroke)
            drawn = [min(drawn[0], bx[0]), min(drawn[1], bx[1]), max(drawn[2], bx[2]), max(drawn[3], bx[3])]
            x += draw.textlength(word, font=font) + space
    result = tuple(int(v) for v in drawn)
    if boxes is not None:
        boxes.append(result)
    return result


def _panel(draw, box: Box, colour: str, boxes: list) -> None:
    draw.rectangle(box, fill=_rgb(colour))
    boxes.append(box)


def _fallback_art(draw, fb: Fallback, area: Box, look: ThumbnailLook, boxes: list) -> None:
    """The focal area drawn without a generated image. Kept inside `area`, which never reaches
    the duration zone for the shapes themselves (the area is clipped above it)."""
    x0, y0, x1, y1 = area
    # shapes stay above the duration zone's top edge when the area reaches the right side
    if x1 > DURATION_ZONE[0]:
        y1 = min(y1, DURATION_ZONE[1] - 10)
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    shape = _rgb(look.shape)
    accent = _rgb(look.accent)
    if fb.kind == "number" and fb.number:
        draw_hook(draw, fb.number, fb.number, look, (x0 + 30, y0 + 30, x1 - 30, y1 - 30), stacked=False,
                  align="center", boxes=boxes)
    elif fb.kind == "chart":
        steps = [0.2, 0.35, 0.3, 0.55, 0.5, 0.8] if fb.direction == "up" else [0.8, 0.6, 0.65, 0.4, 0.45, 0.15]
        left, right, top, bottom = x0 + 40, x1 - 40, y0 + 40, y1 - 40
        pts = [(left + (right - left) * i // (len(steps) - 1), bottom - int((bottom - top) * s)) for i, s in enumerate(steps)]
        draw.line([(left, bottom), (right, bottom)], fill=shape, width=8)
        draw.line(pts, fill=accent, width=22, joint="curve")
        tip = pts[-1]
        draw.ellipse((tip[0] - 26, tip[1] - 26, tip[0] + 26, tip[1] + 26), fill=accent)
        boxes.append((left, top - 26, right + 26, bottom + 4))
    elif fb.kind == "word" and fb.left:
        # Mind Patterns without an image: the accent word, huge, on the channel's colour panel - a
        # different picture for every hook instead of one shape on every card (sample run, fix-3).
        _panel(draw, (x0, y0, x1, y1), look.shape, boxes)
        draw_hook(draw, fb.left, "", look, (x0 + 40, y0 + 40, x1 - 40, y1 - 40), stacked=False,
                  align="center", ink="#FFFFFF", boxes=boxes)
    elif fb.kind == "split":
        mid = (x0 + x1) // 2
        _panel(draw, (x0, y0, mid - 6, y1), look.shape, boxes)
        _panel(draw, (mid + 6, y0, x1, y1), look.accent, boxes)
        if fb.left:
            draw_hook(draw, fb.left, "", look, (x0 + 24, y0 + 24, mid - 30, y1 - 24), stacked=True,
                      align="center", ink="#FFFFFF", boxes=boxes)
        if fb.right:
            draw_hook(draw, fb.right, "", look, (mid + 30, y0 + 24, x1 - 24, y1 - 24), stacked=True,
                      align="center", ink="#FFFFFF", boxes=boxes)
    else:  # "shape": a symbolic figure built from rings and a single accent dot
        r = min(x1 - x0, y1 - y0) // 2 - 30
        for k, width in ((1.0, 14), (0.72, 10), (0.46, 8)):
            rr = int(r * k)
            draw.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), outline=shape, width=width)
        dot = max(18, r // 6)
        draw.ellipse((cx + r // 3 - dot, cy - r // 3 - dot, cx + r // 3 + dot, cy - r // 3 + dot), fill=accent)
        boxes.append((cx - r, cy - r, cx + r, cy + r))


# Each layout: the focal image's area, the hook's box (both chosen clear of the duration zone
# for anything drawn), whether the hook is stacked one word per line, and its alignment.
LAYOUT_GEOMETRY: dict[str, dict] = {
    "left_stack": {"focal": (500, 0, W, H), "hook": (MARGIN, 70, 470, H - 70), "stacked": True, "align": "left"},
    "right_stack": {"focal": (0, 0, 760, H), "hook": (800, 60, W - MARGIN, 560), "stacked": True, "align": "right"},
    "center_low": {"focal": (0, 0, W, H), "hook": (MARGIN, 360, W - MARGIN, 585), "stacked": False, "align": "center"},
    "top_banner": {"focal": (0, 250, W, H), "hook": (MARGIN, 22, W - MARGIN, 228), "stacked": False, "align": "left",
                   "panel": (0, 0, W, 250)},
    "left_block": {"focal": (560, 0, W, H), "hook": (MARGIN, 80, 500, H - 80), "stacked": True, "align": "left",
                   "panel": (0, 0, 560, H)},
    "split": {"focal": (0, 0, 640, H), "hook": (680, 60, W - MARGIN, 560), "stacked": True, "align": "left",
              "panel": (640, 0, W, DURATION_ZONE[1] - 1)},
    # Spec 0033 (Line Item): a slip of paper lies on the picture; "art" is where a fallback is drawn instead.
    "slip_left": {"focal": (0, 0, W, H), "art": (660, 0, W, H), "slip": (40, 40, 640, 660), "hook": (80, 80, 600, 600),
                  "stacked": True, "align": "left"},
    "slip_right": {"focal": (0, 0, W, H), "art": (0, 0, 620, H), "slip": (640, 30, 1240, 580), "hook": (680, 60, 1200, 530),
                   "stacked": True, "align": "left"},
    "slip_low": {"focal": (0, 0, W, H), "art": (0, 0, W, 380), "slip": (40, 400, 990, 690), "hook": (80, 420, 950, 640),
                 "stacked": False, "align": "left"},
}


def _slip(draw, box: Box, look: ThumbnailLook, boxes: list) -> None:
    """A slip of paper torn off at the bottom, with a hard shadow; all of it stays inside `box`."""
    x0, y0, x1, y1 = box
    teeth, shadow = 40, 14
    edge = [(x, y1 - shadow - (22 if n % 2 else 0)) for n, x in enumerate(range(x1 - shadow, x0 - 1, -teeth))]
    paper = [(x0, y0), (x1 - shadow, y0), *edge, (x0, y1 - shadow)]
    draw.polygon([(x + shadow, y + shadow) for x, y in paper], fill=_rgb(look.ink))
    draw.polygon(paper, fill=_rgb(look.background))
    boxes.append(box)


CLAIM_GREY = "#9A9A9A"  # spec 0025, before_after: the faded claim half


def _experiment(look: ThumbnailLook, design: str, hook: str, accent_word: str, focal: bytes | None,
                fallback: Fallback | None) -> Rendered:
    """Spec 0025, CB-2 (and spec 0033: one_line, torn_slip): the experimental designs, in the channel's palette and hook font.
    Nothing drawn reaches DURATION_ZONE; only the background or the focal image shows there."""
    img = Image.new("RGB", SIZE, _rgb(look.background))
    draw = ImageDraw.Draw(img)
    boxes: list[Box] = []
    fb = fallback or Fallback("shape")
    if design == "big_word":
        word = (accent_word or hook).strip()
        draw_hook(draw, word, word, look, (MARGIN, 50, W - MARGIN, 500), stacked=False, align="center", boxes=boxes,
                  max_size=BIG_FONT)
        _fallback_art(draw, Fallback("shape"), (MARGIN - 20, 500, MARGIN + 200, H - 10), look, boxes)
    elif design == "full_illustration":
        if focal is None:
            raise ValueError("full_illustration needs a focal image (spec 0025, CB-4: design 1 is used instead)")
        _paste_cover(img, focal, (0, 0, W, H))
    elif design == "big_number":
        if not fb.number:
            raise ValueError("big_number needs a number (spec 0025, CB-4: design 1 is used instead)")
        art = (800, 60, W - MARGIN, 560)  # the small focal image, above the duration zone
        if focal is not None:
            _paste_cover(img, focal, art)
        else:
            _fallback_art(draw, Fallback("shape"), art, look, boxes)
        # every word of the number in the accent colour ("$455 BILLION", live sample run 2, L-6)
        draw_hook(draw, fb.number, fb.number, look, (MARGIN, 20, 760, 520), stacked=False, align="center", boxes=boxes,
                  ink=look.accent, max_size=BIG_FONT)
        label = (accent_word or "").strip()
        if label:
            draw_hook(draw, label, "", look, (MARGIN, 530, 760, 650), stacked=False, align="center", boxes=boxes)
    elif design == "before_after":
        if not (fb.left and fb.right):
            raise ValueError("before_after needs both sides")
        _panel(draw, (0, 0, 600, H), CLAIM_GREY, boxes)
        _panel(draw, (680, 0, W, DURATION_ZONE[1] - 1), look.accent, boxes)
        draw_hook(draw, fb.left, "", look, (MARGIN, 80, 560, 560), stacked=True, align="center",
                  ink="#FFFFFF", boxes=boxes)
        draw_hook(draw, fb.right, "", look, (720, 60, W - MARGIN, 540), stacked=True, align="center",
                  ink="#FFFFFF", boxes=boxes)
        arrow = [(596, 300), (640, 300), (640, 260), (700, 360), (640, 460), (640, 420), (596, 420)]
        draw.polygon(arrow, fill=_rgb(look.ink))
        boxes.append((596, 260, 700, 460))
    elif design == "one_line":
        # A page of unreadable lines and one that is marked: the hook.
        faint = tuple((a + 2 * b) // 3 for a, b in zip(_rgb(look.shape), _rgb(look.background)))
        for n, (left, right) in enumerate(((520, 180), (640, 120), (430, 200), (0, 0), (560, 150), (470, 190))):
            y = 50 + n * 78 + (150 if n > 3 else 0)
            if left and y + 30 < DURATION_ZONE[1]:
                draw.rectangle((MARGIN, y, MARGIN + left, y + 30), fill=faint)
                draw.rectangle((W - MARGIN - right, y, W - MARGIN, y + 30), fill=faint)
        _panel(draw, (0, 275, W, 485), look.accent, boxes)
        draw_hook(draw, hook, "", look, (MARGIN, 285, W - MARGIN, 475), stacked=False, align="center", ink="#FFFFFF",
                  boxes=boxes)
    elif design == "torn_slip":
        if focal is not None:
            _paste_cover(img, focal, (0, 0, 680, H))
        else:
            _fallback_art(draw, fb, (0, 0, 600, H), look, boxes)
        tear = [(600 + (40 if n % 2 else 0) + 12 * (n % 3), y) for n, y in enumerate(range(0, H + 45, 45))]
        draw.polygon([*tear, (W, H), (W, 0)], fill=_rgb(look.background))
        draw.line(tear, fill=_rgb(look.accent), width=16)
        draw_hook(draw, hook, accent_word, look, (710, 60, W - MARGIN, 560), stacked=True, align="left", boxes=boxes)
    else:
        raise ValueError(f"unknown thumbnail design {design!r}")
    out = BytesIO()
    img.save(out, format="JPEG", quality=JPEG_QUALITY)
    return Rendered(out.getvalue(), boxes)


def render_variant(look: ThumbnailLook, layout: str, hook: str, accent_word: str,
                   focal: bytes | None = None, fallback: Fallback | None = None) -> Rendered:
    """One 1280x720 JPEG variant. `focal` is the generated image or a licensed photo; without it
    `fallback` (default: the channel's shape) is drawn in the focal area. `layout` may also be one
    of the spec 0025 experimental designs."""
    if layout in EXPERIMENT_DESIGNS:
        return _experiment(look, layout, hook, accent_word, focal, fallback)
    if layout not in LAYOUT_GEOMETRY:
        raise ValueError(f"unknown thumbnail layout {layout!r}")
    g = LAYOUT_GEOMETRY[layout]
    img = Image.new("RGB", SIZE, _rgb(look.background))
    draw = ImageDraw.Draw(img)
    boxes: list[Box] = []
    if focal is not None:
        _paste_cover(img, focal, g["focal"])
    else:
        fb = fallback or Fallback("shape")
        area = g.get("art", g["focal"])
        hx0, hy0, hx1, hy1 = g["hook"]
        if fb.kind == "word" and area[1] < hy0 < area[3] and hx0 < area[2] and hx1 > area[0]:
            area = (area[0], area[1], area[2], hy0 - 20)  # the word stays clear of a hook set below it
        _fallback_art(draw, fb, area, look, boxes)
    if "panel" in g:
        colour = look.shape if layout == "left_block" else look.background
        if layout == "top_banner":
            colour = look.ink
        _panel(draw, g["panel"], colour, boxes)
    if "slip" in g:
        _slip(draw, g["slip"], look, boxes)
    ink = None
    if layout in ("left_block", "top_banner"):
        ink = look.background  # light type on the dark panel
    draw_hook(draw, hook, accent_word, look, g["hook"], stacked=g["stacked"], align=g["align"], ink=ink, boxes=boxes)
    out = BytesIO()
    img.save(out, format="JPEG", quality=JPEG_QUALITY)
    return Rendered(out.getvalue(), boxes)
