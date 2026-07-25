"""Generates a YouTube thumbnail for one ASSEMBLED video: a Kie.ai image
+ a short (1-3 word) bold text overlay burned in with Pillow — an
eye-catching image plus a punchy on-image hook, distinct from the full
video title, per user direction.
"""

import uuid
from io import BytesIO
from pathlib import Path

import httpx
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import select

from shared.db import get_session
from shared.kie_client import KieClient
from shared.llm_client import LLMClient
from shared.models import StateTransition, Video, VideoState

ROOT = Path(__file__).resolve().parents[2]
PROMPT_PATH = ROOT / "prompts" / "thumbnail_gen" / "v1.md"
MEDIA_ROOT = ROOT / "data" / "media"

FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
THUMBNAIL_SIZE = (1280, 720)  # YouTube's recommended thumbnail resolution
STROKE_WIDTH = 8
MAX_FONT_SIZE = 140
MIN_FONT_SIZE = 40

THUMBNAIL_SCHEMA = {
    "type": "object",
    "properties": {
        "thumbnail_text": {"type": "string", "description": "1-3 words, ALL CAPS, the sharpest hook"},
        "image_prompt": {"type": "string", "description": "Eye-catching thumbnail background visual, 16:9"},
    },
    "required": ["thumbnail_text", "image_prompt"],
    "additionalProperties": False,
}


def _system_prompt() -> str:
    return PROMPT_PATH.read_text(encoding="utf-8")


async def _download(url: str) -> bytes:
    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.get(url)
    resp.raise_for_status()
    return resp.content


def _fit_font(draw: ImageDraw.ImageDraw, text: str, max_width: int) -> ImageFont.FreeTypeFont:
    size = MAX_FONT_SIZE
    while size > MIN_FONT_SIZE:
        font = ImageFont.truetype(FONT_PATH, size)
        bbox = draw.textbbox((0, 0), text, font=font, stroke_width=STROKE_WIDTH)
        if bbox[2] - bbox[0] <= max_width:
            return font
        size -= 10
    return ImageFont.truetype(FONT_PATH, MIN_FONT_SIZE)


def burn_text(image_bytes: bytes, text: str) -> bytes:
    img = Image.open(BytesIO(image_bytes)).convert("RGB").resize(THUMBNAIL_SIZE)
    draw = ImageDraw.Draw(img)

    font = _fit_font(draw, text, int(THUMBNAIL_SIZE[0] * 0.9))
    bbox = draw.textbbox((0, 0), text, font=font, stroke_width=STROKE_WIDTH)
    text_w, text_h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    x = (THUMBNAIL_SIZE[0] - text_w) / 2 - bbox[0]
    y = THUMBNAIL_SIZE[1] - text_h - 60 - bbox[1]

    draw.text((x, y), text, font=font, fill="white", stroke_width=STROKE_WIDTH, stroke_fill="black")

    out = BytesIO()
    img.save(out, format="JPEG", quality=92)
    return out.getvalue()


async def run_thumbnail_gen() -> str | None:
    async with get_session() as session:
        result = await session.execute(
            select(Video)
            .where(Video.state == VideoState.ASSEMBLED, Video.thumbnail_path.is_(None))
            .order_by(Video.created_at.asc())
            .limit(1)
        )
        video = result.scalar_one_or_none()
        if video is None:
            return None

        llm = LLMClient()
        concept = await llm.generate_json(
            prompt=f"Title: {video.title}\nConcept: {video.concept_anchor}\nBrief:\n{video.brief}",
            schema=THUMBNAIL_SCHEMA,
            system=_system_prompt(),
            max_tokens=1024,
        )

        kie = KieClient()
        image_urls = await kie.generate_image(concept["image_prompt"], aspect_ratio="16:9", resolution="1K")
        image_bytes = await _download(image_urls[0])
        final_bytes = burn_text(image_bytes, concept["thumbnail_text"].upper())

        video_dir = MEDIA_ROOT / str(video.id)
        video_dir.mkdir(parents=True, exist_ok=True)
        (video_dir / "thumbnail.jpg").write_bytes(final_bytes)

        video.thumbnail_path = f"{video.id}/thumbnail.jpg"
        session.add(
            StateTransition(
                id=uuid.uuid4(),
                video_id=video.id,
                from_state=VideoState.ASSEMBLED,
                to_state=VideoState.ASSEMBLED,
                reason=f"thumbnail_gen: text={concept['thumbnail_text']!r}",
            )
        )
        await session.commit()
        return str(video.id)
