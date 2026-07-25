"""Turns one ORIGINALITY_PASSED video's script into a scene breakdown, then
generates one image (Kie.ai) + one narration audio clip (ElevenLabs) per
scene, plus a dedicated image+audio pair for the Shorts cut. Writes an
`assets_manifest` (relative paths under data/media/<video_id>/) and moves
the video to ASSETS_READY. `assembler` renders the actual mp4 from this.
"""

import uuid
from pathlib import Path

import httpx
from sqlalchemy import select

from shared.db import get_session
from shared.kie_client import KieClient
from shared.llm_client import LLMClient
from shared.models import StateTransition, Video, VideoState
from shared.tts_client import TTSClient

ROOT = Path(__file__).resolve().parents[2]
PROMPT_PATH = ROOT / "prompts" / "asset_gen" / "v1.md"
MEDIA_ROOT = ROOT / "data" / "media"

# config/models.yaml: voice_generation.voice_id ("River" - Relaxed, Neutral, Informative)
VOICE_ID = "SAz9YHcvj6GT2YYXdXww"

SCENE_SCHEMA = {
    "type": "object",
    "properties": {
        "scenes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "narration": {"type": "string"},
                    "image_prompt": {"type": "string"},
                },
                "required": ["narration", "image_prompt"],
                "additionalProperties": False,
            },
        },
        "shorts_image_prompt": {"type": "string"},
    },
    "required": ["scenes", "shorts_image_prompt"],
    "additionalProperties": False,
}


def _system_prompt() -> str:
    return PROMPT_PATH.read_text(encoding="utf-8")


async def _download(url: str) -> bytes:
    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.get(url)
    resp.raise_for_status()
    return resp.content


async def run_asset_gen() -> str | None:
    async with get_session() as session:
        result = await session.execute(
            select(Video)
            .where(Video.state == VideoState.ORIGINALITY_PASSED)
            .order_by(Video.created_at.asc())
            .limit(1)
        )
        video = result.scalar_one_or_none()
        if video is None:
            return None

        llm = LLMClient()
        breakdown = await llm.generate_json(
            prompt=f"## Script\n\n{video.script}\n\n## Shorts segment\n\n{video.shorts_segment}",
            schema=SCENE_SCHEMA,
            system=_system_prompt(),
            # The script's full text is echoed back verbatim inside `scenes`,
            # plus an image_prompt per scene - with 15-25 scenes (one every
            # 1-2 sentences, not 4-8 broad ones) the JSON structural overhead
            # and image_prompt text add up fast; needs generous headroom
            # above the script's own token count or the JSON gets truncated
            # mid-string (hit this at 4096, then again margin-of-error at
            # 8192 with the old coarser scene count).
            max_tokens=16384,
        )

        video_dir = MEDIA_ROOT / str(video.id)
        video_dir.mkdir(parents=True, exist_ok=True)

        kie = KieClient()
        tts = TTSClient()

        scene_manifest = []
        for i, scene in enumerate(breakdown["scenes"]):
            image_urls = await kie.generate_image(scene["image_prompt"], aspect_ratio="16:9", resolution="1K")
            image_bytes = await _download(image_urls[0])
            image_name = f"scene_{i}.png"
            (video_dir / image_name).write_bytes(image_bytes)

            audio_bytes = await tts.synthesize(scene["narration"], voice_id=VOICE_ID)
            audio_name = f"scene_{i}.mp3"
            (video_dir / audio_name).write_bytes(audio_bytes)

            scene_manifest.append({"narration": scene["narration"], "image": image_name, "audio": audio_name})

        shorts_image_urls = await kie.generate_image(
            breakdown["shorts_image_prompt"], aspect_ratio="9:16", resolution="1K"
        )
        shorts_image_bytes = await _download(shorts_image_urls[0])
        (video_dir / "shorts.png").write_bytes(shorts_image_bytes)

        shorts_audio_bytes = await tts.synthesize(video.shorts_segment, voice_id=VOICE_ID)
        (video_dir / "shorts.mp3").write_bytes(shorts_audio_bytes)

        video.assets_manifest = {
            "scenes": scene_manifest,
            "shorts": {"image": "shorts.png", "audio": "shorts.mp3"},
        }
        video.state = VideoState.ASSETS_READY
        session.add(
            StateTransition(
                id=uuid.uuid4(),
                video_id=video.id,
                from_state=VideoState.ORIGINALITY_PASSED,
                to_state=VideoState.ASSETS_READY,
                reason=f"asset_gen: {len(scene_manifest)} scenes + shorts image/audio generated",
            )
        )
        await session.commit()
        return str(video.id)
