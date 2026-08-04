"""Generates YouTube publishing metadata for one video after thumbnail_gen:
A/B title variants, description, tags, and chapter markers. Chapter
timestamps are computed from the real per-scene audio durations (ffprobe),
never invented by the LLM. Also generates YouTube's native per-language
`localizations` (title+description, text-only - not dubbed audio, see
docs/adr/0020) for LOCALIZATION_LANGUAGES; a translation failure doesn't
block the video from reaching PENDING_REVIEW, it just ships without
localizations that run. Advances state to PENDING_REVIEW - the last
automated stage before the human review gate.
"""

import asyncio
import logging
import uuid
from pathlib import Path

from sqlalchemy import select

from shared.db import get_session
from shared.llm_client import LLMClient
from shared.models import StateTransition, Video, VideoState

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
PROMPT_PATH = ROOT / "prompts" / "metadata_gen" / "v1.md"
LOCALIZATION_PROMPT_PATH = ROOT / "prompts" / "metadata_gen" / "localization_v1.md"
SOURCES_PATH = ROOT / "config" / "psychology_sources.yaml"
MEDIA_ROOT = ROOT / "data" / "media"

# 18 languages spanning YouTube's largest non-English markets / top RPM
# geos (config/rpm-benchmarks.yaml's country spread) and CLAUDE.md
# section 6's multi-language ambition. YouTube-recognized codes.
LOCALIZATION_LANGUAGES = [
    "es", "pt", "hi", "id", "ja", "ko", "de", "fr", "it", "ru",
    "tr", "ar", "vi", "th", "pl", "nl", "zh-Hans", "tl",
]

LOCALIZATION_SCHEMA = {
    "type": "object",
    "properties": {
        code: {
            "type": "object",
            "properties": {"title": {"type": "string"}, "description": {"type": "string"}},
            "required": ["title", "description"],
            "additionalProperties": False,
        }
        for code in LOCALIZATION_LANGUAGES
    },
    "required": LOCALIZATION_LANGUAGES,
    "additionalProperties": False,
}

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


async def _generate_localizations(llm: LLMClient, title: str, description: str) -> dict | None:
    """Best-effort - a translation-call failure must not block the video
    from reaching PENDING_REVIEW over a nice-to-have layer."""
    try:
        return await llm.generate_json(
            prompt=f"## Title\n\n{title}\n\n## Description\n\n{description}",
            schema=LOCALIZATION_SCHEMA,
            system=LOCALIZATION_PROMPT_PATH.read_text(encoding="utf-8"),
            # 18 languages x (title + full description) + JSON structural
            # overhead (18x2 repeated field names) - found for real:
            # 8192 truncated mid-string ("Unterminated string" JSON parse
            # error) on the very first production run. Same failure class
            # as asset_gen's relevance-check truncation earlier tonight.
            max_tokens=16384,
        )
    except Exception as exc:
        logger.warning("metadata_gen: localization translation failed, shipping without it: %s", exc)
        return None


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

        # Localize the actual title uploader will use (title_variants[0] -
        # see services/uploader/generator.py) + the description, into
        # LOCALIZATION_LANGUAGES. Best-effort, see _generate_localizations.
        localizations = await _generate_localizations(
            llm, result_json["title_variants"][0]["text"], result_json["description"]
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
        video.localizations = localizations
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
                    f"{len(chapters)} chapters, "
                    f"localizations={'none' if localizations is None else f'{len(localizations)} languages'}"
                ),
            )
        )
        await session.commit()
        return str(video.id)
