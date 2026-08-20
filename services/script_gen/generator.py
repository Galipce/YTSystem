"""Turns one IDEA-state video brief into a full narration script, per
prompts/script_gen/v1.md. Processes the oldest pending brief first.
"""

import logging
import uuid
from pathlib import Path

from sqlalchemy import select

from shared.db import claim_oldest_video, get_session
from shared.llm_client import LLMClient
from shared.models import StateTransition, Video, VideoState

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
PROMPT_PATH = ROOT / "prompts" / "script_gen" / "v1.md"
SOURCES_PATH = ROOT / "config" / "psychology_sources.yaml"

# How many recent scripts' unique_angle to show as "already used" context.
# Mirrors originality_gate's own LOOKBACK_N (services/originality_gate/checker.py)
# so this preventive check covers the same window the actual gate compares
# against - no point warning about angle #11 if the gate only looks at 10.
RECENT_ANGLES_LOOKBACK = 10

# Measured from this channel's own TTS voice (~188 words/minute) - see
# prompt's Format section.
TARGET_WORDS_MIN = 1300
TARGET_WORDS_MAX = 1700

# Hard floor, not the soft target above - the youtube-strategist agent's
# 2026-08-20 channel audit found 5 of 11 live videos under 4:00 despite
# the 7-9min prompt target (prompt-only compliance had already produced
# scripts as short as 593 words/~3min with nothing blocking it), and
# specifically called for retiring the sub-4:00 format entirely. 330s
# (5:30) at this channel's measured 188 wpm.
MIN_WORDS_HARD_FLOOR = 1034
MAX_LENGTH_RETRIES = 2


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
        "cta_line": {
            "type": "string",
            "description": "One short spoken sentence (5-12 words) inviting the viewer to like/comment/subscribe, narrated as a distinct closing beat after script's own ending - see prompt Output section for why the wording must vary every time",
        },
    },
    "required": ["unique_angle", "script", "shorts_segment", "cta_line"],
    "additionalProperties": False,
}


def _system_prompt() -> str:
    prompt = PROMPT_PATH.read_text(encoding="utf-8")
    sources = SOURCES_PATH.read_text(encoding="utf-8")
    return f"{prompt}\n\n---\n\n# config/psychology_sources.yaml\n\n```yaml\n{sources}\n```"


async def _recent_angles(session, exclude_id) -> str:
    """Recent unique_angle values, regardless of whether that video passed
    or got blocked - a blocked script's example was still generated and
    can still cause a repeat if reused. This is the same class of blind
    spot as metadata_gen's repeated-title bug (services/metadata_gen/
    generator.py's _recent_query_candidates): the model has no visibility
    into what it already wrote, so it keeps reaching for the same handful
    of relatable examples (procrastination, checking your phone) regardless
    of the actual concept - found for real 2026-08-18: 8 of the channel's
    scripts sat blocked in SCRIPTED because their illustrative example
    matched an unrelated concept's script closely enough to fail
    originality_gate's similarity check."""
    result = await session.execute(
        select(Video.unique_angle)
        .where(Video.unique_angle.is_not(None), Video.id != exclude_id)
        .order_by(Video.created_at.desc())
        .limit(RECENT_ANGLES_LOOKBACK)
    )
    angles = [row[0] for row in result.all()]
    if not angles:
        return "(none yet - this is one of the first scripts)"
    return "\n".join(f"- {a}" for a in angles)


async def run_script_gen() -> str | None:
    async with get_session() as session:
        video_id = await claim_oldest_video(session, Video.state == VideoState.IDEA)
        if video_id is None:
            return None
        video = await session.get(Video, video_id)

        recent_angles = await _recent_angles(session, video.id)

        user_prompt = (
            f"## Brief\n\n"
            f"Title: {video.title}\n"
            f"Concept anchor: {video.concept_anchor}\n"
            f"{video.brief}\n\n"
            f"## Recently used angles/examples (last {RECENT_ANGLES_LOOKBACK} scripts) - "
            f"this video's angle AND its illustrative example/scenario must be genuinely "
            f"different from every one of these, not just a reworded version:\n"
            f"{recent_angles}\n\n"
            "Write the full narration script and pick the Shorts segment per your instructions."
        )

        client = LLMClient()
        result_json = await client.generate_json(
            prompt=user_prompt, schema=SCRIPT_SCHEMA, system=_system_prompt(), max_tokens=6144
        )
        word_count = len(result_json["script"].split())

        # Retry toward the hard floor rather than just logging - a soft
        # warning here let 5 of 11 live videos ship under 4:00 (see
        # MIN_WORDS_HARD_FLOOR's comment). Keeps the longest attempt seen
        # even if every retry still undershoots, instead of discarding
        # earlier progress.
        attempt = 1
        best_json, best_words = result_json, word_count
        while best_words < MIN_WORDS_HARD_FLOOR and attempt <= MAX_LENGTH_RETRIES:
            logger.warning(
                "script_gen: attempt %d was %d words (below the %d hard floor) for video %s - retrying",
                attempt, best_words, MIN_WORDS_HARD_FLOOR, video.id,
            )
            retry_prompt = (
                f"{user_prompt}\n\n"
                f"## Length correction\n\n"
                f"Your previous attempt at this script was only {best_words} words - well short of "
                f"the {TARGET_WORDS_MIN}-{TARGET_WORDS_MAX} word target ({MIN_WORDS_HARD_FLOOR} words is "
                f"the absolute minimum, ~5:30 narrated). Do not pad with filler or repetition - develop "
                f"the concept with more genuine substance: a second angle, more concrete examples, a "
                f"deeper walk-through of the mechanism. Hit the target length with real content."
            )
            result_json = await client.generate_json(
                prompt=retry_prompt, schema=SCRIPT_SCHEMA, system=_system_prompt(), max_tokens=6144
            )
            word_count = len(result_json["script"].split())
            if word_count > best_words:
                best_json, best_words = result_json, word_count
            attempt += 1

        result_json, word_count = best_json, best_words
        if not (TARGET_WORDS_MIN <= word_count <= TARGET_WORDS_MAX):
            logger.warning(
                "script_gen: %s words for video %s, outside the %d-%d target "
                "(~7-9min at this channel's measured TTS speed)%s",
                word_count, video.id, TARGET_WORDS_MIN, TARGET_WORDS_MAX,
                "" if word_count >= MIN_WORDS_HARD_FLOOR else " - still under the hard floor after retries, shipping best attempt",
            )

        video.unique_angle = result_json["unique_angle"]
        video.script = result_json["script"]
        video.shorts_segment = result_json["shorts_segment"]
        video.cta_line = result_json["cta_line"]
        video.state = VideoState.SCRIPTED
        session.add(
            StateTransition(
                id=uuid.uuid4(),
                video_id=video.id,
                from_state=VideoState.IDEA,
                to_state=VideoState.SCRIPTED,
                reason=f"script_gen: angle={result_json['unique_angle']!r}, word_count={word_count}",
            )
        )
        await session.commit()
        return str(video.id)
