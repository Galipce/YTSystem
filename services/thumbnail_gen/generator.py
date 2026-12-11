"""Generates a YouTube thumbnail for one ASSEMBLED video: a Kie.ai image
+ a short (1-3 word) bold text overlay burned in with Pillow — an
eye-catching image plus a punchy on-image hook, distinct from the full
video title, per user direction.
"""

import asyncio
import subprocess
import uuid
from io import BytesIO
from pathlib import Path

import httpx
from PIL import Image, ImageDraw, ImageFont, ImageOps

from shared.config import settings
from shared.db import claim_oldest_video, get_channel, get_session
from shared.kie_client import KieClient
from shared.llm_client import LLMClient
from shared.look import ThumbnailLook, load_look
from shared.models import StateTransition, Video, VideoState
from shared.queue import enqueue_up_to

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
        concept = await llm.generate_json(
            prompt=f"Title: {video.title}\nConcept: {video.concept_anchor}\nBrief:\n{video.brief}",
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
    return str(video.id)
