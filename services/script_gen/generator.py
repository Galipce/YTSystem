"""Turns one IDEA-state video brief into a full narration script, per
prompts/script_gen/<slug>_v<n>.md. Processes the oldest pending brief first.

Spec 0014: a channel with config/channels/<slug>/format.yaml has its script checked by code
(shared/format_rules.py) - length, the first 30 seconds, the Shorts' first sentence. Any break
gets one rewrite with every reason; still breaking, the video is REJECTED and replaced (spec
0011). A passing script is marked (videos.format_rules) so later checks know it was written
under these rules.
"""

import json
import logging
import re
import uuid
from pathlib import Path

from sqlalchemy import select

from shared import format_rules as F
from shared import story_diamond
from shared.actors import SOURCES_MIN, load_actor_rules, source_lines
from shared.concepts import find as find_concept
from shared.concepts import load_concepts
from shared.db import claim_oldest_video, get_channel, get_session
from shared.llm_client import LLMClient
from shared.models import StateTransition, Video, VideoState
from shared.queue import enqueue_up_to, trigger_idea_gen_if_room
from shared.structures import Structure, load_structures, next_structure

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]


def _prompt_path(slug: str) -> Path:
    # The channel's highest version: a changed prompt is a new version file (docs/conventions.md) -
    # v2 spec 0014's format rules, Delta Ledger v3 its sources (spec 0017).
    folder = ROOT / "prompts" / "script_gen"
    versions = [int(m.group(1)) for p in folder.glob(f"{slug}_v*.md")
                if (m := re.fullmatch(rf"{re.escape(slug)}_v(\d+)\.md", p.name))]
    return folder / f"{slug}_v{max(versions, default=1)}.md"


def _sources_path(slug: str) -> Path:
    return ROOT / "config" / "channels" / slug / "sources.yaml"

# How many recent scripts' unique_angle to show as "already used" context.
# Mirrors originality_gate's own LOOKBACK_N (services/originality_gate/checker.py)
# so this preventive check covers the same window the actual gate compares
# against - no point warning about angle #11 if the gate only looks at 10.
RECENT_ANGLES_LOOKBACK = 10

# A channel WITHOUT format.yaml keeps the old behaviour: target/floor word counts from
# channels.script_target_words_* / script_min_words_hard_floor, retried toward the floor up to
# MAX_LENGTH_RETRIES times (the 2026-08-20 audit found 5 of 11 live videos under 4:00 with a
# prompt-only target). Both live channels have format.yaml since spec 0014; the columns are
# dropped later (backlog B-23).
MAX_LENGTH_RETRIES = 2


# Spec 0027: a full Delta Ledger script often needs more than the 120 s a Claude request gets by
# default - 67 of 114 script jobs died on a timeout in the ten days to 2026-12-24, each spending
# requests of the daily allowance. claude_text caps this at CLAUDE_CALL_TIMEOUT_MAX_S.
SCRIPT_TIME_LIMIT_S = 360
# A slow stage's claim holds as long as its job may run (services/script_gen/main.py, job_timeout):
# a video whose job just failed is not taken again at once, ahead of the other channel's.
# Under the 30 min after which self-heal calls an IDEA video stale (scheduler/main.py, STALE_CHECKS).
CLAIM_GRACE_SECONDS = 1560


SCRIPT_SCHEMA = {
    "type": "object",
    "properties": {
        "unique_angle": {
            "type": "string",
            "description": "The specific comparison/contrast/practical-takeaway this script commits to (see the prompt's Structure section) - written before script to force a genuine angle rather than generic fact-narration",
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
        # Spec 0028. In no `required` list on purpose: the Claude CLI returns an answer that breaks
        # a constraint as empty output, and a forgotten corner must not cost the whole script.
        "story_diamond": {
            "type": "object",
            "description": "For each Story Diamond corner, the sentence of script that carries it, copied word for word",
            "properties": {
                "value": {"type": "string", "description": "The sentence giving the new, usable insight"},
                "emotion": {"type": "string", "description": "The sentence that makes the viewer feel the cost"},
                "curiosity": {"type": "string", "description": "The sentence that sets up the contrast, in the first 75 words"},
                "proof": {"type": "string", "description": "The sentence with the named, real source or finding"},
            },
            "additionalProperties": False,
        },
    },
    "required": ["unique_angle", "script", "shorts_segment", "cta_line"],
    "additionalProperties": False,
}

# Spec 0017: a channel with actor rules (Delta Ledger) also lists the script's named sources.
SOURCES_PROPERTY = {
    "type": "array",
    "description": "The named sources the script cites - at least 3 distinct, each who published it and what it is",
    "items": {
        "type": "object",
        "properties": {
            "publisher": {"type": "string", "description": "Who published it, e.g. \"Microsoft\""},
            "document": {"type": "string", "description": "What it is, e.g. \"FY2026 Q1 earnings call\""},
        },
        "required": ["publisher", "document"],
        "additionalProperties": False,
    },
}


def _schema(with_sources: bool) -> dict:
    if not with_sources:
        return SCRIPT_SCHEMA
    return {
        **SCRIPT_SCHEMA,
        "properties": {**SCRIPT_SCHEMA["properties"], "sources": SOURCES_PROPERTY},
        "required": [*SCRIPT_SCHEMA["required"], "sources"],
    }


def sources_breaks(result: dict) -> list[str]:
    """Spec 0017, requirement 5: at least 3 distinct named sources (code only)."""
    lines = source_lines(result.get("sources") if isinstance(result.get("sources"), list) else [])
    if len(lines) < SOURCES_MIN:
        return [f"sources: {len(lines)} distinct named sources, at least {SOURCES_MIN} "
                "(each one publisher and one document; the same publisher and document count once)"]
    return []


def _system_prompt(slug: str) -> str:
    prompt = _prompt_path(slug).read_text(encoding="utf-8")
    sources = _sources_path(slug).read_text(encoding="utf-8")
    return f"{prompt}\n\n---\n\n# config/channels/{slug}/sources.yaml\n\n```yaml\n{sources}\n```"


async def _recent_angles(session, exclude_id, channel_id) -> str:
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
        .where(Video.unique_angle.is_not(None), Video.id != exclude_id, Video.channel_id == channel_id)
        .order_by(Video.created_at.desc())
        .limit(RECENT_ANGLES_LOOKBACK)
    )
    angles = [row[0] for row in result.all()]
    if not angles:
        return "(none yet - this is one of the first scripts)"
    return "\n".join(f"- {a}" for a in angles)


# How many of the channel's earlier structure ids "least recently used" looks back over - far more
# than any channel's structure count, so every structure's last use is seen.
STRUCTURE_HISTORY = 50


async def _pick_structure(session, slug: str, video) -> Structure:
    """Spec 0019, requirement 3 (plan R-4): never the structure of the channel's newest other video
    that has one and is not REJECTED - a failed, replaced video does not block its structure."""
    result = await session.execute(
        select(Video.script_structure)
        .where(Video.channel_id == video.channel_id, Video.id != video.id,
               Video.script_structure.is_not(None), Video.state != VideoState.REJECTED)
        .order_by(Video.created_at.desc())
        .limit(STRUCTURE_HISTORY)
    )
    return next_structure(load_structures(slug), result.scalars().all())


def _structure_section(structure: Structure) -> str:
    return (f"## Episode structure (spec 0019): {structure.name}\n\n"
            "Follow these steps in this order; every rule in your instructions still holds.\n\n"
            f"{structure.outline}\n\n")


def _subject_names(slug: str, video) -> list[str]:
    """What the opening must name (requirement 4): the concept's labels on a channel with a
    concept list, the anchor's main actor otherwise (empty = nothing to name)."""
    concepts = load_concepts(slug)
    if concepts is not None:
        concept = find_concept(concepts, video.concept_anchor)
        return list(concept.labels) if concept else [video.concept_anchor or ""]
    return [video.main_actor] if video.main_actor else []


def format_breaks(result: dict, fmt: F.Format, subject_names: list[str], concept_names: list[str] | None = None,
                  number_first: bool = False) -> list[str]:
    """Every format rule this answer breaks (spec 0014 requirements 2, 4, 6; spec 0024
    requirement 6) - code only."""
    out = []
    length = F.length_break(fmt, F.word_count(result.get("script")))
    if length:
        out.append(length)
    out += F.opening_breaks(result.get("script"), subject_names)
    out += F.hook_breaks(result.get("script"), concept_names, number_first)
    out += F.shorts_breaks(result.get("shorts_segment"))
    return out


def _corners(result: dict) -> dict[str, str]:
    return story_diamond.check(result.get("script"), result.get("story_diamond"))


def _length_line(fmt: F.Format) -> str:
    line = f"- `script` length: {fmt.words_min}-{fmt.words_max} words."
    if fmt.words_target:
        line += f" Aim for about {fmt.words_target} words; a script under {fmt.words_min} words is refused."
    return line + "\n"


def _rewrite_prompt(user_prompt: str, previous: dict, breaks: list[str], fmt: F.Format | None,
                    corners: list[str] | None = None) -> str:
    """The one rewrite request (spec 0014). Spec 0027: it carries the previous answer - without it
    the model wrote a new script from nothing, short again - and, when the script was too short,
    how many words are missing."""
    words = F.word_count(previous.get("script"))
    length_help = ""
    if fmt is not None and words < fmt.words_min:
        goal = fmt.words_target or fmt.words_min
        length_help = (
            f"\n\nThe previous script has {words} words: add at least {fmt.words_min - words} words, aim for "
            f"about {goal - words} more. Keep what already works and develop it with new sourced or concrete "
            "substance: another example, another data point, a deeper walk-through of the mechanism."
        )
    return (
        f"{user_prompt}\n\n## Your previous answer\n\n"
        f"```json\n{json.dumps(previous, ensure_ascii=False, indent=1)}\n```\n\n"
        "## Your previous script broke these rules - fix every one\n\n"
        + "\n".join(f"- {b}" for b in breaks)
        + length_help
        + ("\n\n## Also missing from the Story Diamond (never invent anything to fill a corner)\n\n"
           + "\n".join(f"- {c}" for c in corners) if corners else "")
        + "\n\nRevise the previous answer and return every field in full, not only the changed parts. "
        "Do not pad with filler or repetition and do not cut the payoff: change the "
        "substance or the opening so every rule holds."
    )


async def run_script_gen() -> str | None:
    async with get_session() as session:
        video_id = await claim_oldest_video(session, Video.state == VideoState.IDEA, grace_seconds=CLAIM_GRACE_SECONDS)
        if video_id is None:
            return None
        video = await session.get(Video, video_id)
        channel = await get_channel(session, video.channel_id)
        fmt = F.load_format(channel.slug)
        with_sources = load_actor_rules(channel.slug) is not None  # spec 0017

        recent_angles = await _recent_angles(session, video.id, video.channel_id)
        structure = await _pick_structure(session, channel.slug, video)
        video.script_structure = structure.id  # kept on a rejected video too, for the record

        format_section = ""
        if fmt is not None:
            format_section = (
                f"## Format (checked by code - spec 0014)\n\n"
                + _length_line(fmt)
                + (f"- Main actor to name in the first 75 words: {video.main_actor}\n" if video.main_actor else "")
                # Spec 0024 (requirement 6): the strongest number or claim first.
                + ("- The first sentence contains a number: the claim's own figure or the one that tests it. "
                   "The first 75 words state both the claim and the figure that tests it. If the material holds "
                   "neither figure, never invent one: say the claim came with zero figures.\n" if with_sources else "")
                + (f"- The concept ({video.concept_anchor}) is named within the first 40 words.\n"
                   if load_concepts(channel.slug) is not None else "")
                + '- Never open with background or history: no "In <year>", "Back in", "For decades", '
                '"To understand" or "Let\'s start with".\n'
                + "\n"
            )
        user_prompt = (
            f"## Brief\n\n"
            f"Title: {video.title}\n"
            f"Concept anchor: {video.concept_anchor}\n"
            f"{video.brief}\n\n"
            f"{format_section}"
            f"{_structure_section(structure)}"
            f"## Recently used angles/examples (last {RECENT_ANGLES_LOOKBACK} scripts) - "
            f"this video's angle AND its illustrative example/scenario must be genuinely "
            f"different from every one of these, not just a reworded version:\n"
            f"{recent_angles}\n\n"
            "Write the full narration script and pick the Shorts segment per your instructions. "
            "Fill `story_diamond` with the four sentences of `script`, copied word for word."
        )

        client = LLMClient()

        async def ask(prompt: str) -> dict:
            return await client.generate_json(
                prompt=prompt, schema=_schema(with_sources), system=_system_prompt(channel.slug), max_tokens=6144,
                effort="medium", time_limit_s=SCRIPT_TIME_LIMIT_S,
            )

        result_json = await ask(user_prompt)

        if fmt is not None or with_sources:
            names = _subject_names(channel.slug, video)
            # Spec 0024: Mind Patterns names its concept within 40 words; Delta Ledger (the channel
            # with actor rules) opens with a number.
            concept_names = names if load_concepts(channel.slug) is not None else None

            def all_breaks(result: dict) -> list[str]:
                out = format_breaks(result, fmt, names, concept_names, with_sources) if fmt is not None else []
                return out + (sources_breaks(result) if with_sources else [])

            breaks = all_breaks(result_json)
            if breaks:
                # Requirement 2/4/6: one rewrite for every break together (AC-7) - spec 0017's
                # sources count the same way.
                logger.warning("script_gen: video %s breaks the format rules - one rewrite: %s", video.id, "; ".join(breaks))
                result_json = await ask(_rewrite_prompt(
                    user_prompt, result_json, breaks, fmt, story_diamond.missing(_corners(result_json))))
                breaks = all_breaks(result_json)
            if breaks:
                video.state = VideoState.REJECTED
                video.claimed_at = None
                session.add(StateTransition(
                    id=uuid.uuid4(), video_id=video.id, from_state=VideoState.IDEA, to_state=VideoState.REJECTED,
                    reason="script_gen: format rules still broken after one rewrite (spec 0014) - replaced: "
                    + "; ".join(breaks) + f"; {story_diamond.summary(_corners(result_json))}",
                ))
                await session.commit()
                logger.warning("script_gen: video %s rejected - %s", video.id, "; ".join(breaks))
                rejected = True
            else:
                if fmt is not None:
                    video.format_rules = F.MARK
                rejected = False
            word_count = F.word_count(result_json["script"])
        else:
            rejected = False
            result_json, word_count = await _legacy_length(ask, user_prompt, result_json, channel, video)

        if not rejected:
            video.unique_angle = result_json["unique_angle"]
            video.script = result_json["script"]
            video.shorts_segment = result_json["shorts_segment"]
            video.cta_line = result_json["cta_line"]
            if with_sources:
                video.sources = source_lines(result_json["sources"])  # spec 0017: the Sources block's lines
            video.state = VideoState.SCRIPTED
            video.claimed_at = None  # release the claim now, not after grace_seconds - see Video.claimed_at's docstring
            session.add(
                StateTransition(
                    id=uuid.uuid4(),
                    video_id=video.id,
                    from_state=VideoState.IDEA,
                    to_state=VideoState.SCRIPTED,
                    reason=f"script_gen: angle={result_json['unique_angle']!r}, word_count={word_count}, "
                    f"{story_diamond.summary(_corners(result_json))}",
                )
            )
            await session.commit()

    if rejected:
        # Spec 0011: a gate rejection starts the replacement at once (under the limits).
        await trigger_idea_gen_if_room(video.channel_id)
        return None
    # Chained immediately, not left to originality_gate's own cron tick -
    # without this a video could sit SCRIPTED for hours even with a
    # completely idle originality_gate worker (found for real 2026-08-23,
    # same underlying gap across every stage: fixed per-stage cron cadence
    # doesn't know when the PREVIOUS stage just handed it fresh work).
    # enqueue_up_to (2026-08-24): sweeps up backlog too - see
    # shared/queue.py's docstring. The embedding model is CPU-only but
    # small, so a moderate cap.
    await enqueue_up_to(
        "check_originality", "originality_gate", 3, Video.state == VideoState.SCRIPTED, Video.originality_score.is_(None)
    )
    return str(video.id)


async def _legacy_length(ask, user_prompt: str, result_json: dict, channel, video) -> tuple[dict, int]:
    """The pre-0014 behaviour for a channel without format.yaml: retry toward the hard floor
    and keep the longest attempt, then ship it (a warning only)."""
    target_min = channel.script_target_words_min
    target_max = channel.script_target_words_max
    hard_floor = channel.script_min_words_hard_floor
    word_count = len(result_json["script"].split())
    attempt = 1
    best_json, best_words = result_json, word_count
    while best_words < hard_floor and attempt <= MAX_LENGTH_RETRIES:
        logger.warning(
            "script_gen: attempt %d was %d words (below the %d hard floor) for video %s - retrying",
            attempt, best_words, hard_floor, video.id,
        )
        result_json = await ask(
            f"{user_prompt}\n\n"
            f"## Length correction\n\n"
            f"Your previous attempt at this script was only {best_words} words - well short of "
            f"the {target_min}-{target_max} word target ({hard_floor} words is "
            f"the absolute minimum). Do not pad with filler or repetition - develop "
            f"the concept with more genuine substance: a second angle, more concrete examples, a "
            f"deeper walk-through of the mechanism. Hit the target length with real content."
        )
        word_count = len(result_json["script"].split())
        if word_count > best_words:
            best_json, best_words = result_json, word_count
        attempt += 1
    if not (target_min <= best_words <= target_max):
        logger.warning(
            "script_gen: %s words for video %s, outside the %d-%d target%s",
            best_words, video.id, target_min, target_max,
            "" if best_words >= hard_floor else " - still under the hard floor after retries, shipping best attempt",
        )
    return best_json, best_words
