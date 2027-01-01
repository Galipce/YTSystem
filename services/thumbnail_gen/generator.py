"""Generates a YouTube thumbnail for one ASSEMBLED video.

Spec 0025: a long-form video whose idea carries a thumbnail concept gets ONE thumbnail
(make_thumbnail), used as is: the channel's five designs (look.yaml: three 0023 layouts, then two
experiments) take turns video by video (next_design: rotation slots 1-5 per channel). The 0023
machinery stays: a focal image from the image model or a licensed Commons photo, the hook set by
shared/thumbnail_render.py, the honesty check, a fallback composition when no image can be had.
Videos made under spec 0023 keep their three variants. A video without a concept (made before
0023) keeps the path below, unchanged (plan 0023, A-3).

Before spec 0023: a Kie.ai image
+ a short (1-3 word) bold text overlay burned in with Pillow — an
eye-catching image plus a punchy on-image hook, distinct from the full
video title, per user direction.
"""

import asyncio
import logging
import re
import subprocess
import uuid
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

import httpx
from sqlalchemy import select
from PIL import Image, ImageDraw, ImageFont, ImageOps

from shared.commons_client import CommonsClient
from shared.config import settings
from shared.db import claim_oldest_video, get_channel, get_session
from shared.fact_check import corrections_note
from shared.image_client import ImageClient, ImageUnavailable, _check_decodes
from shared.kie_client import KieClient
from shared.llm_client import LLMClient
from shared.look import ThumbnailLook, load_look
from shared.models import StateTransition, Video, VideoState
from shared.queue import enqueue_up_to
from shared.thumbnail_concept import MAX_HOOK_WORDS, honesty_problems, numbers_in, words
from shared.thumbnail_render import Fallback, render_variant

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
MEDIA_ROOT = ROOT / "data" / "media"


def _prompt_path(slug: str) -> Path:
    return ROOT / "prompts" / "thumbnail_gen" / f"{slug}_v1.md"

FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
THUMBNAIL_SIZE = (1280, 720)  # YouTube's recommended thumbnail resolution
MAX_FONT_SIZE = 140
MIN_FONT_SIZE = 40
# YouTube renders its own duration badge in the bottom-right corner over
# every thumbnail - found for real: a wide, centered text's own right edge
# reached into that exact region ("STAGE 1 OF 3"'s "3" sat under the
# badge). Fixed bottom-LEFT anchor (see youtube-strategist agent's
# 2026-08-20 thumbnail audit, template T1 "Verdict Split") sidesteps this
# entirely instead of centering-then-clamping.
LEFT_MARGIN = 60
BOTTOM_MARGIN = 60
BOX_PADDING = 24
MAX_TEXT_WIDTH_FRAC = 0.75
TEXT_COLOR = "white"


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    """A look colour, e.g. "#C41E1E" (config/channels/<slug>/look.yaml since spec 0019) - locked per channel
    (not per-video) per the youtube-strategist audit: same accent color
    across every thumbnail is the single biggest driver of feed
    recognition, every high-performing channel measured used exactly one,
    channel-wide, never varying."""
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)

THUMBNAIL_SCHEMA = {
    "type": "object",
    "properties": {
        "thumbnail_text": {"type": "string", "description": "2-4 words, ALL CAPS, meaningful on its own with zero video context - never a step/part label"},
        "image_prompt": {"type": "string", "description": "Eye-catching thumbnail background visual, 16:9"},
    },
    "required": ["thumbnail_text", "image_prompt"],
    "additionalProperties": False,
}


def _system_prompt(slug: str) -> str:
    return _prompt_path(slug).read_text(encoding="utf-8")


STILL_SUFFIXES = {".png", ".jpg", ".jpeg"}
VIDEO_SUFFIXES = {".mp4"}
FRAME_TIMEOUT_S = 30


class ThumbnailSourceMissing(Exception):
    """No usable background: Kie.ai unavailable and no scene of the video's own footage to
    take a frame from (spec 0009, CB-4)."""


def _frame_sources(manifest: dict | None, video_dir: Path) -> list[Path]:
    """Every scene visual that exists on disk, in scene order (spec 0009, CB-1)."""
    scenes = (manifest or {}).get("scenes") or []
    if not scenes:
        raise ThumbnailSourceMissing(f"no scenes in assets_manifest for {video_dir.name}")
    found = []
    for scene in scenes:
        visual = scene.get("visual")
        if not visual:
            continue
        path = video_dir / Path(visual).name
        if path.suffix.lower() in STILL_SUFFIXES | VIDEO_SUFFIXES and path.is_file():
            found.append(path)
    if not found:
        raise ThumbnailSourceMissing(f"no scene visual found on disk in {video_dir}")
    return found


def _frame_source(manifest: dict | None, video_dir: Path) -> Path:
    """The first scene visual that exists on disk."""
    return _frame_sources(manifest, video_dir)[0]


def _first_usable_frame(sources: list[Path]) -> tuple[bytes, Path]:
    """Tries each source in order; fails only when none gives a frame (review round 1, F-2 /
    CB-4)."""
    errors = []
    for source in sources:
        try:
            return _fallback_frame(source), source
        except ThumbnailSourceMissing as exc:
            errors.append(str(exc))
    raise ThumbnailSourceMissing("no usable scene frame: " + "; ".join(errors))


def _extract_frame(path: Path) -> bytes:
    """A still as-is; a clip's middle frame as PNG. Anything unreadable is a named error."""
    if path.suffix.lower() in STILL_SUFFIXES:
        data = path.read_bytes()
    else:
        try:
            probe = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                 "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
                capture_output=True, text=True, timeout=FRAME_TIMEOUT_S,
            )
            middle = float(probe.stdout.strip()) / 2
            out = subprocess.run(
                ["ffmpeg", "-v", "error", "-ss", f"{middle:.3f}", "-i", str(path),
                 "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "-"],
                capture_output=True, timeout=FRAME_TIMEOUT_S,
            )
        except (subprocess.TimeoutExpired, ValueError, OSError) as exc:
            raise ThumbnailSourceMissing(f"no frame from {path.name}: {exc!r}") from exc
        if out.returncode != 0:
            raise ThumbnailSourceMissing(
                f"no frame from {path.name}: ffmpeg exit {out.returncode} "
                f"{out.stderr.decode(errors='replace')[:200]}"
            )
        data = out.stdout
    try:
        # A full decode, not verify(): a truncated JPEG passes verify() and only fails when
        # decoded (VERIFY round 1, V-1).
        Image.open(BytesIO(data)).load()
    except Exception as exc:
        raise ThumbnailSourceMissing(f"no readable image from {path.name}: {exc!r}") from exc
    return data


def _cover_16_9(data: bytes) -> bytes:
    """Centre-crop to the thumbnail's 16:9 before `burn_text`'s plain resize, so a portrait or
    4:3 stock source is cropped like the assembler does, never squashed (review round 1, F-1)."""
    img = Image.open(BytesIO(data)).convert("RGB")
    out = BytesIO()
    ImageOps.fit(img, THUMBNAIL_SIZE, method=Image.LANCZOS).save(out, format="PNG")
    return out.getvalue()


def _fallback_frame(source: Path) -> bytes:
    return _cover_16_9(_extract_frame(source))


async def _background(image_prompt: str, manifest: dict | None, video_dir: Path) -> tuple[bytes, str]:
    """Kie.ai's image when it is configured and answers; otherwise a frame of the video's own
    footage (spec 0009, CB-1/CB-2). Returns the bytes and the source note for the history."""
    if settings.kie_api_key:
        try:
            kie = KieClient()
            image_urls = await kie.generate_image(image_prompt, aspect_ratio="16:9", resolution="1K")
            return await _download(image_urls[0]), "kie"
        except Exception as exc:
            why = f"kie failed: {type(exc).__name__}"
    else:
        why = "kie: not configured"
    sources = _frame_sources(manifest, video_dir)
    frame, source = await asyncio.to_thread(_first_usable_frame, sources)
    return frame, f"frame {source.name} ({why})"


async def _download(url: str) -> bytes:
    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.get(url)
    resp.raise_for_status()
    return resp.content


def _fit_font(draw: ImageDraw.ImageDraw, text: str, max_width: int, font_path: str = FONT_PATH) -> ImageFont.FreeTypeFont:
    size = MAX_FONT_SIZE
    while size > MIN_FONT_SIZE:
        font = ImageFont.truetype(font_path, size)
        bbox = draw.textbbox((0, 0), text, font=font)
        if bbox[2] - bbox[0] <= max_width:
            return font
        size -= 10
    return ImageFont.truetype(font_path, MIN_FONT_SIZE)


def _text_width(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> int:
    bbox = draw.textbbox((0, 0), text, font=font)
    return bbox[2] - bbox[0]


def _layout_text(draw: ImageDraw.ImageDraw, text: str, max_width: int,
                 font_path: str = FONT_PATH) -> tuple[str, ImageFont.FreeTypeFont]:
    """One line when it fits at some size down to MIN_FONT_SIZE; otherwise two
    balanced lines. Free models do not always keep thumbnail_text to 2-4
    words, and a single line that overflows at the minimum size pushed the
    box under YouTube's duration badge (B-1).

    Limit: text that does not fit even as two lines at MIN_FONT_SIZE (one
    huge word, or roughly 60+ capitals) still overflows - backlog B-9."""
    font = _fit_font(draw, text, max_width, font_path)
    words = text.split()
    if _text_width(draw, text, font) <= max_width or len(words) < 2:
        return text, font
    split = min(
        range(1, len(words)),
        key=lambda i: max(len(" ".join(words[:i])), len(" ".join(words[i:]))),
    )
    wrapped = " ".join(words[:split]) + "\n" + " ".join(words[split:])
    # Fit the two-line block itself: its width is its widest line in
    # pixels, which need not be the line with more characters.
    return wrapped, _fit_font(draw, wrapped, max_width, font_path)


def burn_text(image_bytes: bytes, text: str, accent_color: tuple[int, int, int] | None = None,
              look: ThumbnailLook | None = None) -> bytes:
    """The text in the channel's own thumbnail system (spec 0019): `look` sets the box colour,
    text colour, font and layout; without it, today's bottom-left box in `accent_color`."""
    img = Image.open(BytesIO(image_bytes)).convert("RGB").resize(THUMBNAIL_SIZE)
    draw = ImageDraw.Draw(img)
    font_path = look.font_path if look else FONT_PATH
    box_fill = _hex_to_rgb(look.box) if look else accent_color
    text_fill = _hex_to_rgb(look.text) if look else TEXT_COLOR
    layout = look.layout if look else "bottom_left_box"

    if layout == "top_band":
        # A full-width band along the top edge: nowhere near YouTube's duration badge
        # (bottom-right), and nothing like the bottom-left box (spec 0019).
        text, font = _layout_text(draw, text, THUMBNAIL_SIZE[0] - 2 * LEFT_MARGIN, font_path)
        bbox = draw.multiline_textbbox((0, 0), text, font=font)
        text_h = bbox[3] - bbox[1]
        band_bottom = text_h + 2 * BOX_PADDING
        draw.rectangle([0, 0, THUMBNAIL_SIZE[0], band_bottom], fill=box_fill)
        draw.multiline_text((LEFT_MARGIN - bbox[0], BOX_PADDING - bbox[1]), text, font=font, fill=text_fill)
    elif layout == "side_slip":
        # A strip down the whole left side (spec 0033), far from the duration badge.
        text, font = _layout_text(draw, text, 560 - 2 * BOX_PADDING, font_path)
        bbox = draw.multiline_textbbox((0, 0), text, font=font)
        draw.rectangle([0, 0, bbox[2] - bbox[0] + 2 * BOX_PADDING, THUMBNAIL_SIZE[1]], fill=box_fill)
        draw.multiline_text((BOX_PADDING - bbox[0], (THUMBNAIL_SIZE[1] - bbox[3] + bbox[1]) // 2 - bbox[1]), text, font=font,
                            fill=text_fill)
    else:
        text, font = _layout_text(draw, text, int(THUMBNAIL_SIZE[0] * MAX_TEXT_WIDTH_FRAC) - 2 * BOX_PADDING, font_path)
        bbox = draw.multiline_textbbox((0, 0), text, font=font)
        text_w, text_h = bbox[2] - bbox[0], bbox[3] - bbox[1]

        # Fixed bottom-left anchor, solid accent-color box behind the text
        # (template T1) - stays clear of YouTube's own duration badge
        # (bottom-right) for anything that fits in two lines at MIN_FONT_SIZE
        # (_layout_text; longer text is backlog B-9), and gives every thumbnail
        # the same instantly-recognizable two-tone treatment.
        box_left = LEFT_MARGIN
        box_bottom = THUMBNAIL_SIZE[1] - BOTTOM_MARGIN
        box_top = box_bottom - text_h - 2 * BOX_PADDING - bbox[1]
        box_right = box_left + text_w + 2 * BOX_PADDING
        draw.rectangle([box_left, box_top, box_right, box_bottom], fill=box_fill)

        text_x = box_left + BOX_PADDING - bbox[0]
        text_y = box_top + BOX_PADDING - bbox[1]
        draw.multiline_text((text_x, text_y), text, font=font, fill=text_fill)

    out = BytesIO()
    img.save(out, format="JPEG", quality=92)
    return out.getvalue()


# --- Spec 0023 / 0025: one thumbnail from the idea's thumbnail concept ---------------------------

# The guard every focal-image prompt carries (requirement 5, plan R-9): the image model never
# draws text, a logo, a real person's likeness, or a photo-like picture of a real event or place.
IMAGE_GUARD = (
    "No text, no letters, no numbers, no logos, no real people, no recognisable faces. "
    "An illustration, not a photograph; it must not look like a photo of a real event or place. "
    "16:9 composition."
)
FALLBACK_KINDS = ("shape", "number", "chart", "split")
# Spec 0025: designs that never use a focal image (no image is requested for them, CB-2 / PB-2).
NO_IMAGE_DESIGNS = ("big_word", "before_after", "one_line")
NO_PERSON_CHANNELS = ("mind_patterns", "line_item")  # their thumbnails show no person and name none (specs 0023, 0033)
SLOTS = 5  # the channel's five designs: look.thumbnail.designs, slot n = designs[n - 1]
SLOT_LOOKBACK = 20  # recent thumbnails read to find the channel's last slot
BEFORE_AFTER_MAX_WORDS = 2

# What Claude is told about the design it makes the thumbnail for (prompts v3 say the rest).
DESIGN_NOTES = {
    "left_stack": "the hook stacked on the left, the focal image on the right",
    "right_stack": "the focal image on the left, the hook stacked on the right",
    "center_low": "the focal image over the whole frame, the hook centred low",
    "top_banner": "the hook in a banner across the top, the focal image below",
    "left_block": "the hook on a dark block on the left, the focal image on the right",
    "split": "the focal image on the left, the hook on a panel on the right",
    "slip_left": "the focal image over the whole frame, the hook stacked on a torn paper slip on the left",
    "slip_right": "the focal image over the whole frame, the hook stacked on a torn paper slip on the right",
    "slip_low": "the focal image over the whole frame, the hook on a torn paper slip along the bottom",
    "one_line": "EXPERIMENT - no image: a page of unreadable lines with one marked line, and the hook printed on it; "
                "image_prompt is ignored",
    "torn_slip": "EXPERIMENT - the focal image on the left, torn off along a jagged edge, the hook stacked on the right",
    "big_word": "EXPERIMENT - no image: the accent word alone fills most of the frame on the channel's "
                "flat colour; image_prompt is ignored",
    "full_illustration": "EXPERIMENT - the focal illustration fills the whole frame with NO text; make the "
                         "image tell the idea on its own (hook and accent word are still required, not drawn)",
    "big_number": "EXPERIMENT - a number from the script fills most of the frame beside a small image, the "
                  "accent word as a one-word label under it: fallback kind \"number\" with that number, "
                  "written exactly as the script writes it",
    "before_after": "EXPERIMENT - no image: the frame split in two with an arrow, the claim on a faded grey "
                    "half and the reality on an accent half: fallback kind \"split\" with left = the claim "
                    f"and right = the reality, 1-{BEFORE_AFTER_MAX_WORDS} words each; image_prompt is ignored",
}

# No count, length or enum constraint: the Claude CLI turns an answer that breaks one into no
# output (Known trap A-8; live CB-6 samples, big_word answered a kind outside the enum). Kinds and
# directions are checked in code (_fallback_from).
SPEC_SCHEMA = {
    "type": "object",
    "properties": {
        "framing": {"type": "string"},
        "image_prompt": {"type": "string"},
        "hook": {"type": "string"},
        "accent_word": {"type": "string"},
        "names": {"type": "array", "items": {"type": "string"}},
        "person": {"type": "string"},
        "fallback": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "description": " | ".join(FALLBACK_KINDS)},
                "number": {"type": "string"},
                "direction": {"type": "string", "description": "up | down"},
                "left": {"type": "string"},
                "right": {"type": "string"},
            },
            "required": ["kind"],
        },
    },
    "required": ["framing", "image_prompt", "hook", "accent_word", "names", "person", "fallback"],
}


def _thumbnail_prompt_path(slug: str) -> Path:
    return ROOT / "prompts" / "thumbnail_gen" / f"{slug}_v3.md"


def _design_request(video: Video, look, design: str, extra: str = "") -> str:
    concept = video.thumbnail_concept or {}
    return (
        f"Title: {video.title}\n"
        f"Concept: {video.concept_anchor}\n"
        f"Thumbnail concept: focal subject = {concept.get('focal_subject')!r}; hook = {concept.get('hook')!r}; "
        f"accent word = {concept.get('accent_word')!r}; style = {concept.get('style')!r}\n"
        f"Channel styles: {', '.join(look.styles)}\n"
        f"Design: {design} - {DESIGN_NOTES[design]}\n\n"
        f"{corrections_note(video)}"
        f"Script (every number and name on a thumbnail must appear in it word for word):\n{video.script or ''}\n"
        f"{extra}"
    )


def _guarded_prompt(look, image_prompt: str, names) -> str:
    """The focal-image prompt as sent: the channel's image style, the variant's subject with
    every declared name removed (no likeness, no logo - AC-4), and the guard."""
    text = " ".join((image_prompt or "").split())
    for name in sorted({n.strip() for n in names if n and n.strip()}, key=len, reverse=True):
        # whole words only: a declared "Apple" never turns "pineapple" into "pine" (review r1, Info-3b)
        text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", "", text, flags=re.IGNORECASE)
    text = " ".join(text.split())
    return f"{look.image_style} Subject: {text} {IMAGE_GUARD}"


def _fallback_from(spec: dict | None, slug: str) -> Fallback:
    """A rise or fall chart only with the direction the checked variant spec declared; anything
    else is the channel's neutral shape - a fallback never tells a trend the story may not
    (review r1, M-2)."""
    spec = spec or {}
    kind = spec.get("kind") if spec.get("kind") in FALLBACK_KINDS else "shape"
    direction = spec.get("direction") if spec.get("direction") in ("up", "down") else None
    if slug == "mind_patterns" or kind == "shape":
        return Fallback("shape")
    fb = Fallback(kind, number=str(spec.get("number") or "").strip(), direction=direction or "down",
                  left=str(spec.get("left") or "").strip(), right=str(spec.get("right") or "").strip())
    if kind == "chart" or (kind == "number" and not fb.number) or (kind == "split" and not (fb.left and fb.right)):
        return Fallback("chart", direction=direction) if direction else Fallback("shape")
    return fb


def _spec_problems(spec: dict, video: Video, slug: str) -> list[str]:
    """Why this variant spec cannot be offered: hook shape (requirement 1/4) or honesty
    (requirement 5 - every number and declared name verbatim in the script)."""
    problems = []
    hook_words = words(spec.get("hook") or "")
    if not 1 <= len(hook_words) <= MAX_HOOK_WORDS:
        problems.append(f"hook must be 1-{MAX_HOOK_WORDS} words")
    accent = words(spec.get("accent_word") or "")
    if len(accent) != 1 or accent[0] not in hook_words:
        problems.append("accent_word must be one word of the hook")
    if slug in NO_PERSON_CHANNELS and (spec.get("person") or "").strip():
        # Mind Patterns (and Line Item) is never a photograph and names no person (AC-5, A-10): refused, so nothing
        # about the person reaches Commons or the image model (review r5, Low-1).
        problems.append("Mind Patterns variants name no person: person must be empty" if slug == "mind_patterns"
                        else "this channel's thumbnails name no person: person must be empty")
    # an entry with no letter or digit is no name (live CB-6 samples: the model wrote names ['""'],
    # two quote characters, which refused an honest big_number - review round 2, finding 1)
    names = [n for n in list(spec.get("names") or []) if isinstance(n, str) and re.search(r"\w", n)]
    names += [spec["person"]] if (spec.get("person") or "").strip() else []
    texts = [spec.get("hook") or ""] + _fallback_from(spec.get("fallback"), slug).texts()
    problems += honesty_problems(texts, names, video.script or "")
    return problems


def _safe_fallback_hook(video: Video) -> tuple[str, str]:
    """The hook a replacement fallback variant carries: the concept's hook when it is honest,
    else its words without numbers (or the accent word alone)."""
    concept = video.thumbnail_concept or {}
    hook, accent = concept.get("hook") or "", concept.get("accent_word") or ""
    if not honesty_problems([hook], [], video.script or ""):
        return hook, accent
    kept = [w for w in hook.split() if not numbers_in(w)]
    if not kept:
        return "WATCH", "WATCH"
    accent = accent if accent in kept else kept[-1]
    return " ".join(kept[:MAX_HOOK_WORDS]), accent


def _design_problems(spec: dict, video: Video, slug: str, design: str) -> list[str]:
    """Spec 0025, plan step 3: the 0023 checks (hook, person, honesty) plus the design's own."""
    problems = _spec_problems(spec, video, slug)
    fb = _fallback_from(spec.get("fallback"), slug)
    if design == "big_number" and not (fb.kind == "number" and fb.number):
        problems.append("big_number needs fallback kind number with a figure the script writes")
    elif design == "big_number" and not re.search(r"\d", fb.number):
        # a number in words ("one and a half percent") is no big number (live sample run 2, L-6)
        problems.append("big_number needs a figure written with digits, as the script writes it")
    if design == "before_after":
        sides = [words(fb.left), words(fb.right)] if fb.kind == "split" else []
        if not sides or not all(1 <= len(side) <= BEFORE_AFTER_MAX_WORDS for side in sides):
            problems.append(f"before_after needs fallback kind split with left and right of "
                            f"1-{BEFORE_AFTER_MAX_WORDS} words each")
    return problems


def _cleaned(spec):
    """The answer with every `person` / `names` entry that holds no letter or digit cleared: the
    model writes '""' (two quote characters) for "nobody" (live sample runs, L-5)."""
    if not isinstance(spec, dict):
        return spec
    spec = dict(spec)
    person = spec.get("person")
    spec["person"] = person if isinstance(person, str) and re.search(r"\w", person) else ""
    spec["names"] = [n for n in list(spec.get("names") or []) if isinstance(n, str) and re.search(r"\w", n)]
    return spec


async def _one_spec(llm, video: Video, slug: str, look, design: str) -> dict | None:
    """One thumbnail spec for `design`; a refused one is asked for again once, then None (the
    caller falls back). A failed request is None too - production never stops on it."""
    system = _thumbnail_prompt_path(slug).read_text(encoding="utf-8")
    request = _design_request(video, look, design)
    try:
        spec = _cleaned(await llm.generate_json(prompt=request, schema=SPEC_SCHEMA, system=system, max_tokens=2048))
    except Exception as exc:  # a missing spec never stops production (0023 requirement 7)
        logger.warning("thumbnail_gen: %s request failed for %s: %r", design, video.id, exc)
        return None
    problems = _design_problems(spec, video, slug, design) if isinstance(spec, dict) else ["no spec"]
    if not problems:
        return spec
    logger.warning("thumbnail_gen: %s %s refused (%s) - asking once more", video.id, design, "; ".join(problems))
    try:
        spec = _cleaned(await llm.generate_json(
            prompt=request + f"\nYour thumbnail was refused: {'; '.join(problems)}. Return it again, fixed.",
            schema=SPEC_SCHEMA, system=system, max_tokens=2048))
        problems = _design_problems(spec, video, slug, design) if isinstance(spec, dict) else ["no spec"]
    except Exception as exc:
        problems = [f"remake failed: {exc!r}"]
    if problems:
        logger.warning("thumbnail_gen: %s %s refused again (%s) - fallback", video.id, design, "; ".join(problems))
        return None
    return spec


async def _focal(spec: dict, look, video: Video, images: ImageClient | None, commons: CommonsClient):
    """(image bytes or None, image source, credit record or None)."""
    person = (spec.get("person") or "").strip()
    if person:
        photo = await commons.find_person_photo(person)
        if photo is None:
            return None, "fallback:no-licensed-photo", None  # the person is not shown
        try:
            data = await commons.fetch(photo)
            _check_decodes(data)  # a download that is no image is "no photo" (review r1, M-1)
            return data, "commons", photo.record()
        except Exception as exc:
            logger.warning("thumbnail_gen: commons photo fetch failed for %s: %r", video.id, exc)
            return None, "fallback:photo-fetch-failed", None
    if images is None:
        return None, "fallback:no-image-service", None
    names = list(spec.get("names") or []) + [video.main_actor or ""]
    try:
        return await images.generate(_guarded_prompt(look, spec.get("image_prompt") or "", names)), \
            f"{images.provider}:{images.model}", None
    except ImageUnavailable as exc:
        logger.warning("thumbnail_gen: %s focal image unavailable: %r", video.id, exc)
        return None, f"fallback:{type(exc).__name__}", None


def _image_client() -> ImageClient | None:
    try:
        return ImageClient()
    except Exception as exc:  # misconfigured provider: every variant is a fallback, never a stop
        logger.error("thumbnail_gen: image client unavailable: %r", exc)
        return None


async def make_thumbnail(video: Video, slug: str, design: str, slot: int | None = None, llm=None,
                         images: ImageClient | None = None, commons: CommonsClient | None = None,
                         out_dir: Path | None = None) -> list[dict]:
    """Spec 0025: the one thumbnail of a long-form video with a thumbnail concept, in `design`
    (the slot's design; the samples pass one directly). Returns the one-entry variant list.
    CB-4: big_number without an honest number becomes design 1 (a new design-1 spec); a design
    that cannot be drawn (full_illustration without an image, before_after without its sides)
    becomes design 1's fallback composition; any other design without an image uses its own
    fallback composition. At most one focal image is requested (an image only after a spec passes)."""
    look = load_look(slug).thumbnail
    llm = llm or LLMClient()
    commons = commons or CommonsClient()
    out_dir = out_dir or (MEDIA_ROOT / str(video.id))
    out_dir.mkdir(parents=True, exist_ok=True)
    first = look.designs[0]
    used, replaced = design, False
    spec = await _one_spec(llm, video, slug, look, design)
    if spec is None and design == "big_number":  # CB-4 (a): no honest number - design 1 instead
        used, replaced = first, True
        spec = await _one_spec(llm, video, slug, look, used)
    focal, source, credit = None, "fallback:refused-twice", None
    if spec is not None and used not in NO_IMAGE_DESIGNS:
        focal, source, credit = await _focal(spec, look, video, images, commons)
    elif spec is not None:
        source = "no-image-design"
    if (used == "full_illustration" and focal is None) or (used == "before_after" and spec is None):
        used, replaced = first, True  # CB-4 (b): cannot be drawn - design 1's fallback composition
    from_spec = spec is not None and not (design == "full_illustration" and replaced)
    if from_spec:
        hook, accent = spec["hook"], spec["accent_word"]
        fb, framing = _fallback_from(spec.get("fallback"), slug), spec.get("framing") or ""
    else:  # the concept's honest hook on a fallback composition (0023's replacement rule)
        hook, accent = _safe_fallback_hook(video)
        fb, framing = _fallback_from(None, slug), "fallback composition"
    if slug in NO_PERSON_CHANNELS and fb.kind == "shape" and used in look.layouts:
        fb = Fallback("word", left=accent)  # the hook's own accent word, not one shape on every card
    rendered = await asyncio.to_thread(render_variant, look, used, hook, accent, focal, fb)
    (out_dir / "thumbnail-1.jpg").write_bytes(rendered.data)
    image_design = used not in NO_IMAGE_DESIGNS
    return [{
        "path": f"{video.id}/thumbnail-1.jpg",
        "hook": " ".join(hook.split()),
        "accent_word": accent,
        "layout": used,  # the design actually drawn (0023 readers show it)
        "design": used,
        "slot": slot,
        "made_at": datetime.now(timezone.utc).isoformat(),
        "framing": framing,
        # marked "fallback" on the card: an image design without an image, a replaced design, or a
        # spec refused twice
        "fallback": replaced or spec is None or (image_design and focal is None),
        "image_source": source,
        "names": list(spec.get("names") or []) if from_spec else [],
        "photo": credit,  # a licensed photo's record only when it is shown (_focal gives None otherwise)
        "credit": (credit or {}).get("credit"),
    }]


def _last_thumbnails_query(channel_id, video_id, limit: int = SLOT_LOOKBACK):
    """Columns only (plan R-6, no JSON path in SQL): the channel's recent thumbnail lists."""
    return (
        select(Video.thumbnail_variants)
        .where(Video.channel_id == channel_id, Video.thumbnail_variants.is_not(None), Video.id != video_id)
        .order_by(Video.created_at.desc()).limit(limit)
    )


async def next_design(session, video: Video, look) -> tuple[int, str]:
    """Spec 0025, CB-3: the slot after the channel's last one (the newest made_at among its recent
    one-thumbnail videos), whatever design that video fell back to; slot 1 when there is none.
    Nothing is written here: a run that fails before its commit leaves its slot for the retry."""
    rows = (await session.execute(_last_thumbnails_query(video.channel_id, video.id))).scalars().all()
    entries = [vs[0] for vs in rows
               if isinstance(vs, list) and len(vs) == 1 and isinstance(vs[0], dict)
               and vs[0].get("slot") in range(1, SLOTS + 1)]
    if not entries:
        slot = 1
    else:
        last = max(entries, key=lambda e: str(e.get("made_at") or ""))
        slot = last["slot"] % SLOTS + 1
    return slot, look.designs[slot - 1]


async def run_thumbnail_gen() -> str | None:
    async with get_session() as session:
        video_id = await claim_oldest_video(
            session, Video.state == VideoState.ASSEMBLED, Video.thumbnail_path.is_(None)
        )
        if video_id is None:
            return None
        video = await session.get(Video, video_id)
        channel = await get_channel(session, video.channel_id)

        llm = LLMClient()
        if getattr(video, "thumbnail_concept", None):
            # Spec 0025: one thumbnail, the channel's next design; used as is (no pick at review).
            slot, design = await next_design(session, video, load_look(channel.slug).thumbnail)
            variants = await make_thumbnail(video, channel.slug, design, slot=slot, llm=llm, images=_image_client())
            v = variants[0]
            video.thumbnail_variants = variants
            video.thumbnail_selected = 0
            video.thumbnail_path = v["path"]
            video.claimed_at = None
            session.add(
                StateTransition(
                    id=uuid.uuid4(),
                    video_id=video.id,
                    from_state=VideoState.ASSEMBLED,
                    to_state=VideoState.ASSEMBLED,
                    reason=f"thumbnail_gen: slot {slot} {design} -> {v['design']}: {v['hook']!r} {v['image_source']}"
                           + (" (fallback)" if v["fallback"] else ""),
                )
            )
            await session.commit()
        else:
            await _one_thumbnail(session, video, channel, llm)
    await _after_thumbnail()
    return str(video.id)


async def _one_thumbnail(session, video: Video, channel, llm) -> None:
    """Before spec 0023 (no thumbnail concept): one thumbnail, as before (plan 0023, A-3)."""
    concept = await llm.generate_json(
        prompt=f"Title: {video.title}\nConcept: {video.concept_anchor}\nBrief:\n{video.brief}\n\n{corrections_note(video)}",
        schema=THUMBNAIL_SCHEMA,
        system=_system_prompt(channel.slug),
        max_tokens=1024,
    )

    video_dir = MEDIA_ROOT / str(video.id)
    image_bytes, source = await _background(concept["image_prompt"], video.assets_manifest, video_dir)
    # Spec 0019: the channel's own thumbnail system (config/channels/<slug>/look.yaml); the
    # thumbnail_accent_color column is no longer read.
    final_bytes = burn_text(image_bytes, concept["thumbnail_text"].upper(), look=load_look(channel.slug).thumbnail)

    video_dir.mkdir(parents=True, exist_ok=True)
    (video_dir / "thumbnail.jpg").write_bytes(final_bytes)

    video.thumbnail_path = f"{video.id}/thumbnail.jpg"
    video.claimed_at = None  # release the claim now, not after grace_seconds - see Video.claimed_at's docstring
    session.add(
        StateTransition(
            id=uuid.uuid4(),
            video_id=video.id,
            from_state=VideoState.ASSEMBLED,
            to_state=VideoState.ASSEMBLED,
            reason=f"thumbnail_gen: text={concept['thumbnail_text']!r} source={source}",
        )
    )
    await session.commit()


async def _after_thumbnail() -> None:
    # Chained immediately - see script_gen's identical comment for why
    # (2026-08-23). Harmless if quality_gate hasn't finished yet:
    # metadata_gen's own claim condition needs BOTH thumbnail_path and
    # vidpulse_score set (scheduler/main.py's STALE_CHECKS), so this is a
    # no-op until quality_gate's own chained enqueue also fires.
    # enqueue_up_to (2026-08-24): sweeps up backlog too - see
    # shared/queue.py's docstring. metadata_gen is LLM-only, light.
    await enqueue_up_to(
        "generate_metadata",
        "metadata_gen",
        3,
        Video.state == VideoState.ASSEMBLED,
        Video.thumbnail_path.is_not(None),
        Video.vidpulse_score.is_not(None),
        Video.metadata_description.is_(None),
    )
