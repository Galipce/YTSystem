"""Generates YouTube publishing metadata for one video after thumbnail_gen:
A/B title variants, description, tags, and chapter markers. Chapter
timestamps are computed from the real per-scene audio durations (ffprobe),
never invented by the LLM. Advances state to METADATA_READY — the last
automated stage before the not-yet-built human review gate.
"""

import asyncio
import uuid
from pathlib import Path

from sqlalchemy import select

from shared.db import get_session
from shared.llm_client import LLMClient
from shared.models import StateTransition, Video, VideoState

ROOT = Path(__file__).resolve().parents[2]
PROMPT_PATH = ROOT / "prompts" / "metadata_gen" / "v1.md"
SOURCES_PATH = ROOT / "config" / "psychology_sources.yaml"
MEDIA_ROOT = ROOT / "data" / "media"

METADATA_SCHEMA = {
    "type": "object",
    "properties": {
        "title_variants": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"text": {"type": "string"}, "rationale": {"type": "string"}},
                "required": ["text", "rationale"],
                "additionalProperties": False,
            },
        },
        "description": {"type": "string"},
        "tags": {"type": "array", "items": {"type": "string"}},
        "chapters": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"scene_index": {"type": "integer"}, "label": {"type": "string"}},
                "required": ["scene_index", "label"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["title_variants", "description", "tags", "chapters"],
    "additionalProperties": False,
}


def _system_prompt() -> str:
    prompt = PROMPT_PATH.read_text(encoding="utf-8")
    sources = SOURCES_PATH.read_text(encoding="utf-8")
    return f"{prompt}\n\n---\n\n# config/psychology_sources.yaml\n\n```yaml\n{sources}\n```"


async def _ffprobe_duration(path: Path) -> float:
    proc = await asyncio.create_subprocess_exec(
        "ffprobe",
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(path),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {stderr.decode(errors='replace')}")
    return float(stdout.decode().strip())


async def _scene_start_times(video_dir: Path, scenes: list[dict]) -> list[float]:
    """Real cumulative start time (seconds) of each scene, from actual
    per-scene audio durations - never guessed."""
    starts = []
    cursor = 0.0
    for scene in scenes:
        starts.append(cursor)
        cursor += await _ffprobe_duration(video_dir / scene["audio"])
    return starts


async def run_metadata_gen() -> str | None:
    async with get_session() as session:
        result = await session.execute(
            select(Video)
            .where(
                Video.state == VideoState.ASSEMBLED,
                Video.thumbnail_path.is_not(None),
                Video.vidpulse_score.is_not(None),  # quality_gate: no metadata/review/upload without a passing VidPulse score
                Video.metadata_description.is_(None),
            )
            .order_by(Video.created_at.asc())
            .limit(1)
        )
        video = result.scalar_one_or_none()
        if video is None:
            return None

        manifest = video.assets_manifest
        scenes = manifest["scenes"]
        video_dir = MEDIA_ROOT / str(video.id)

        scene_summaries = "\n".join(f"{i}: {s['narration']}" for i, s in enumerate(scenes))
        prompt = (
            f"Title: {video.title}\nSub-niche: {video.sub_niche}\n"
            f"Concept anchor: {video.concept_anchor}\nBrief:\n{video.brief}\n\n"
            f"## Scenes (index: narration)\n{scene_summaries}"
        )

        llm = LLMClient()
        result_json = await llm.generate_json(
            prompt=prompt, schema=METADATA_SCHEMA, system=_system_prompt(), max_tokens=4096
        )

        scene_starts = await _scene_start_times(video_dir, scenes)
        chapters = [
            {"label": ch["label"], "start_s": round(scene_starts[ch["scene_index"]], 1)}
            for ch in result_json["chapters"]
            if 0 <= ch["scene_index"] < len(scene_starts)
        ]
        chapters.sort(key=lambda c: c["start_s"])
        if chapters and chapters[0]["start_s"] != 0.0:
            # YouTube requires the first chapter to start at 0:00.
            chapters[0]["start_s"] = 0.0

        video.metadata_titles = result_json["title_variants"]
        video.metadata_description = result_json["description"]
        video.metadata_tags = result_json["tags"]
        video.metadata_chapters = chapters
        video.contains_synthetic_media = True
        # Straight to PENDING_REVIEW - nothing else automated happens
        # between "metadata is ready" and "a human needs to look at it"
        # (CLAUDE.md's human review gate), so there's no reason to make
        # METADATA_READY a separate resting state that needs its own
        # trigger to advance.
        video.state = VideoState.PENDING_REVIEW

        session.add(
            StateTransition(
                id=uuid.uuid4(),
                video_id=video.id,
                from_state=VideoState.ASSEMBLED,
                to_state=VideoState.PENDING_REVIEW,
                reason=(
                    f"metadata_gen: {len(result_json['title_variants'])} title variants, "
                    f"{len(chapters)} chapters"
                ),
            )
        )
        await session.commit()
        return str(video.id)
