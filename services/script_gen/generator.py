"""Turns one IDEA-state video brief into a full narration script, per
prompts/script_gen/v1.md. Processes the oldest pending brief first.
"""

import uuid
from pathlib import Path

from sqlalchemy import select

from shared.db import get_session
from shared.llm_client import LLMClient
from shared.models import StateTransition, Video, VideoState

ROOT = Path(__file__).resolve().parents[2]
PROMPT_PATH = ROOT / "prompts" / "script_gen" / "v1.md"
SOURCES_PATH = ROOT / "config" / "psychology_sources.yaml"


SCRIPT_SCHEMA = {
    "type": "object",
    "properties": {
        "unique_angle": {
            "type": "string",
            "description": "The specific comparison/contrast/practical-takeaway this script commits to (see prompt Structure step 2) - written before script to force a genuine angle rather than generic fact-narration",
        },
        "script": {"type": "string", "description": "The full long-form narration script"},
        "shorts_segment": {
            "type": "string",
            "description": "Verbatim excerpt from script chosen as the self-contained Shorts cut",
        },
    },
    "required": ["unique_angle", "script", "shorts_segment"],
    "additionalProperties": False,
}


def _system_prompt() -> str:
    prompt = PROMPT_PATH.read_text(encoding="utf-8")
    sources = SOURCES_PATH.read_text(encoding="utf-8")
    return f"{prompt}\n\n---\n\n# config/psychology_sources.yaml\n\n```yaml\n{sources}\n```"


async def run_script_gen() -> str | None:
    async with get_session() as session:
        result = await session.execute(
            select(Video).where(Video.state == VideoState.IDEA).order_by(Video.created_at.asc()).limit(1)
        )
        video = result.scalar_one_or_none()
        if video is None:
            return None

        user_prompt = (
            f"## Brief\n\n"
            f"Title: {video.title}\n"
            f"Concept anchor: {video.concept_anchor}\n"
            f"{video.brief}\n\n"
            "Write the full narration script and pick the Shorts segment per your instructions."
        )

        client = LLMClient()
        result_json = await client.generate_json(
            prompt=user_prompt, schema=SCRIPT_SCHEMA, system=_system_prompt(), max_tokens=6144
        )

        video.unique_angle = result_json["unique_angle"]
        video.script = result_json["script"]
        video.shorts_segment = result_json["shorts_segment"]
        video.state = VideoState.SCRIPTED
        session.add(
            StateTransition(
                id=uuid.uuid4(),
                video_id=video.id,
                from_state=VideoState.IDEA,
                to_state=VideoState.SCRIPTED,
                reason=f"script_gen: angle={result_json['unique_angle']!r}",
            )
        )
        await session.commit()
        return str(video.id)
