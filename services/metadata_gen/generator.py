"""Generates YouTube publishing metadata for one video after thumbnail_gen:
A/B title variants, description, tags, and chapter markers. Chapter
timestamps are computed from the real per-scene audio durations (ffprobe),
never invented by the LLM. Also generates YouTube's native per-language
`localizations` (title+description, text-only - not dubbed audio, see
docs/decisions/0020) for LOCALIZATION_LANGUAGES; a translation failure doesn't
block the video from reaching PENDING_REVIEW, it just ships without
localizations that run. Advances state to PENDING_REVIEW - the last
automated stage before the human review gate - or to REJECTED when the
metadata still breaks a YouTube hard limit after its one regeneration (spec 0011).
"""

import asyncio
import logging
import random
import re
import uuid
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from sqlalchemy import select

from shared.fact_check import corrections_note
from shared.db import claim_oldest_video, get_channel, get_session
from shared.llm_client import LLMClient
from shared.models import StateTransition, TrendSnapshot, Video, VideoState
from shared.concepts import find as find_concept
from shared.concepts import load_concepts, with_source_line, without_source_line
from shared.youtube_metadata import OFF, Search, Topic, hard_breaks, localization_breaks, validate
from shared.title_rules import RECENT_WINDOW as TITLE_RECENT_WINDOW
from shared.actors import SOURCES_MIN, TITLE_WINDOW, load_actor_rules, recent_long_form, with_sources, without_sources
from shared.queue import trigger_idea_gen_if_room

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
LOCALIZATION_PROMPT_PATH = ROOT / "prompts" / "metadata_gen" / "localization_v1.md"
MEDIA_ROOT = ROOT / "data" / "media"

QUERY_CANDIDATES_LOOKBACK = timedelta(days=14)


# Spec 0024: the first prompt version whose titles lead with the search term. A video made
# before 0024 has no term and keeps the version below it (plan R-7).
SEARCH_PROMPT_VERSION = 4


def _prompt_path(slug: str, searched: bool = True) -> Path:
    # The channel's highest version: v2 `keyword` per variant (spec 0008); Mind Patterns v3
    # concept-first titles (spec 0013); Delta Ledger v3 actor titles, no Sources line (spec 0017);
    # v4 titles that start with the search term (spec 0024).
    folder = ROOT / "prompts" / "metadata_gen"
    versions = [int(m.group(1)) for p in folder.glob(f"{slug}_v*.md")
                if (m := re.fullmatch(rf"{re.escape(slug)}_v(\d+)\.md", p.name))]
    if not searched:
        versions = [v for v in versions if v < SEARCH_PROMPT_VERSION]
    return folder / f"{slug}_v{max(versions, default=2)}.md"


def _sources_path(slug: str) -> Path:
    return ROOT / "config" / "channels" / slug / "sources.yaml"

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
                "properties": {
                    "text": {"type": "string"},
                    "keyword": {"type": "string"},  # the matched search phrase, verbatim; "" if none (spec 0008)
                    "rationale": {"type": "string"},
                },
                "required": ["text", "keyword", "rationale"],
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
        "shorts_title": {
            "type": "string",
            "description": "Own title for the Shorts cut, NOT a copy of title_variants - see prompt's Shorts section",
        },
        "shorts_description": {
            "type": "string",
            "description": "Own 2-3 line written-for-viewers description for the Shorts cut - NOT the spoken shorts_segment narration text, see prompt's Shorts section",
        },
    },
    "required": ["title_variants", "description", "tags", "chapters", "shorts_title", "shorts_description"],
    "additionalProperties": False,
}


def _system_prompt(slug: str, searched: bool = True) -> str:
    prompt = _prompt_path(slug, searched).read_text(encoding="utf-8")
    sources = _sources_path(slug).read_text(encoding="utf-8")
    return f"{prompt}\n\n---\n\n# config/channels/{slug}/sources.yaml\n\n```yaml\n{sources}\n```"


async def _recent_query_candidates(niche: str, limit: int = 15) -> str:
    """Real phrasings people actually type into YouTube search
    (trend_collector's youtube_autocomplete rows) - per youtube-strategist
    audit (2026-08-17): the channel's own top-ranked video for its exact
    title still gets 0 views, while competitors with 4-44 views rank for
    plain-language queries their title matches verbatim. The gap is query
    selection, not indexing - titles need one of these matched near-
    verbatim, not a paraphrase, see prompts/metadata_gen/v1.md.

    LIMIT used to be applied in SQL, before dedup - collect_youtube_
    autocomplete runs each seed keyword against every geo, so near-
    identical rows (the same phrase, 5-6 geo copies) could eat most of
    the slots before dedup ever ran. Found for real: a retroactive title
    backfill converged on "Human behavior [psychology] explained: ..."
    for 8 of 9 videos - one seed keyword's own geo-copies had crowded out
    every other candidate. Fetch everything in the window, dedupe, THEN
    shuffle+truncate, so repeat calls (e.g. one per video in a batch)
    don't all get handed the same head-of-list phrase either."""
    since = datetime.now(timezone.utc) - QUERY_CANDIDATES_LOOKBACK
    async with get_session() as session:
        result = await session.execute(
            select(TrendSnapshot.keyword)
            .where(
                TrendSnapshot.source == "youtube_autocomplete",
                TrendSnapshot.category == niche,
                TrendSnapshot.collected_at >= since,
            )
        )
        raw_keywords = result.scalars().all()
    if not raw_keywords:
        return "(no fresh query data - fall back to the concept name itself, but flag this in title rationale)"
    unique_keywords = list(dict.fromkeys(raw_keywords))
    random.shuffle(unique_keywords)
    return "\n".join(f"- {k}" for k in unique_keywords[:limit])


async def _video_specific_candidates(concept_anchor: str) -> str:
    """This niche's collected pool (3 fixed seed keywords in
    config/niches.yaml) turned out dominated by generic "human behavior
    explained"-style phrases - real search queries, but broad enough to
    fit almost any video in the niche, which is why a retroactive title
    backfill converged on the same head-term for 8/9 videos even after
    _recent_query_candidates' dedup fix (see that function's docstring).
    Querying autocomplete live with THIS video's own concept_anchor as
    the seed gets genuinely topic-specific results instead (e.g. "loss
    aversion" -> "loss aversion bias", "loss aversion prospect theory") -
    this is the primary candidate list; _recent_query_candidates is the
    fallback when this returns nothing."""
    seed = re.split(r"[(,]", concept_anchor)[0].strip()
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.get(
                "https://suggestqueries.google.com/complete/search",
                params={"client": "firefox", "ds": "yt", "hl": "en", "gl": "us", "q": seed},
            )
            r.raise_for_status()
            suggestions = r.json()[1]
    except Exception as e:
        logger.warning("metadata_gen: video-specific autocomplete failed for %r: %s", seed, e)
        return ""
    return "\n".join(f"- {s}" for s in suggestions[:10])


async def _generate_localizations(
    llm: LLMClient, title: str, description: str, instructions: str = ""
) -> dict | None:
    """Best-effort - a translation-call failure must not block the video
    from reaching PENDING_REVIEW over a nice-to-have layer."""
    try:
        localizations = await llm.generate_json(
            # Instructions come BEFORE the text to translate, in their own
            # section - never appended to the description, where a translator
            # could take them as text (spec 0008, review round 1 M-1).
            prompt=f"{instructions}## Title\n\n{title}\n\n## Description\n\n{description}",
            schema=LOCALIZATION_SCHEMA,
            system=LOCALIZATION_PROMPT_PATH.read_text(encoding="utf-8"),
            # 18 languages x (title + full description) + JSON structural
            # overhead (18x2 repeated field names) - found for real:
            # 8192 truncated mid-string ("Unterminated string" JSON parse
            # error) on the very first production run. Same failure class
            # as asset_gen's relevance-check truncation earlier tonight.
            max_tokens=16384,
        )
        # YouTube hard-caps video titles at 100 chars - found for real
        # (2026-08-20): a French translation came back at 101 and
        # videos.update(localizations) rejected all 18 languages. This used
        # to clamp the title to 97 + "..."; spec 0008 cuts nothing silently:
        # an over-long translation is a hard break (shared/youtube_metadata),
        # sent back once, then the video is blocked at review.
        return localizations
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


def _chapters(result_json: dict, scene_starts: list[float]) -> list[dict]:
    chapters = [
        {"label": ch["label"], "start_s": round(scene_starts[ch["scene_index"]], 1)}
        for ch in result_json["chapters"]
        if 0 <= ch["scene_index"] < len(scene_starts)
    ]
    chapters.sort(key=lambda c: c["start_s"])
    if chapters and chapters[0]["start_s"] != 0.0:
        # YouTube requires the first chapter to start at 0:00.
        chapters[0]["start_s"] = 0.0
    return chapters


def _fields(video, result_json: dict, chapters: list[dict], localizations: dict | None) -> SimpleNamespace:
    """The video's metadata as the uploader would send it - what spec 0008 validates."""
    return SimpleNamespace(
        title=video.title,
        metadata_titles=result_json["title_variants"],
        metadata_description=result_json["description"],
        metadata_tags=result_json["tags"],
        metadata_chapters=chapters,
        shorts_title=result_json["shorts_title"],
        shorts_description=result_json["shorts_description"],
        shorts_segment=video.shorts_segment,
        youtube_video_id=None,
        localizations=localizations,
        sources=getattr(video, "sources", None),
        search_term=getattr(video, "search_term", None),
    )


def _translation_fix(breaks) -> str:
    lines = "\n".join(f"- {b}" for b in breaks)
    return (
        "## Instructions (not part of the text to translate)\n\n"
        "Your previous translations broke these YouTube limits - translate again so that every title is at "
        "most 100 characters and every description at most 5000 bytes (UTF-8), rewriting rather than "
        f"cutting words off:\n{lines}\n\n"
    )


def _fix_note(breaks) -> str:
    lines = "\n".join(f"- {b}" for b in breaks)
    return (
        "\n\n## Your previous answer broke these YouTube limits or channel rules - return the whole answer "
        f"again with them fixed (rewrite, do not cut words off)\n{lines}"
    )


def _inject_sources(result_json: dict, concept, topic: Topic | None = None) -> None:
    """Spec 0013, requirement 7: the source line is the list's, never the model's.
    Spec 0017, requirement 5: the "Sources:" block is the script's, added by the system."""
    if topic is not None:
        result_json["description"] = with_sources(result_json["description"], list(topic.sources))
        result_json["shorts_description"] = with_sources(result_json["shorts_description"], list(topic.sources))
    if concept is OFF or concept is None:
        return
    result_json["description"] = with_source_line(result_json["description"], concept)
    result_json["shorts_description"] = with_source_line(result_json["shorts_description"], concept)


def _localized_sources(localizations: dict | None, concept, topic: Topic | None = None) -> dict | None:
    """Every translated description carries the same line (or block), in English and unchanged."""
    if not localizations:
        return localizations
    if topic is not None:
        localizations = {
            lang: {**entry, "description": with_sources(entry.get("description"), list(topic.sources))}
            for lang, entry in localizations.items()
        }
    if concept is OFF or concept is None:
        return localizations
    return {
        lang: {**entry, "description": with_source_line(entry.get("description"), concept)}
        for lang, entry in localizations.items()
    }


def _topic_section(topic: Topic) -> str:
    """Spec 0017: what the titles must do - checked by code after the answer."""
    recent = "\n".join(f"- {t}" for t in topic.recent_titles) or "(none)"
    return (
        "\n\n## Title rules (checked by code - spec 0017)\n"
        f"- Main actor: {topic.actor} - name it within the first 4 words of EVERY title variant.\n"
        '- Never use the word "quietly" in any title or the Shorts title.\n'
        "- No title variant may open with the same first 3 words as any of these recent titles:\n"
        f"{recent}\n"
        '- Do not write a "Sources:" block or line - the system adds the script\'s own list.'
    )


def _search_section(search: Search) -> str:
    """Spec 0024: what the titles must do - checked by code after the answer."""
    recent = "\n".join(f"- {t}" for t, _ in search.recent) or "(none)"
    return (
        "\n\n## Title rules (checked by code - spec 0024)\n"
        f"- Search term: {search.term} - EVERY title variant starts with it, word for word (letter case may differ).\n"
        '- Never the shapes "Why ... Quietly ..." or "<Name> Said/Says ... . What/Did/Do/Does ...?".\n'
        '- Never use the word "quietly" in any title or the Shorts title.\n'
        "- After the search term, no title variant may start with the same three words as any of these "
        "recent titles (after their own search term):\n"
        f"{recent}"
    )


async def _recent_titles(session, channel_id, exclude_id) -> tuple[tuple[str, str | None], ...]:
    """Spec 0024: the channel's last 10 long-form titles, newest first, each with its own search
    term (None for a video made before 0024)."""
    recent = await recent_long_form(session, channel_id, TITLE_RECENT_WINDOW, exclude_id=exclude_id)
    rows = (await session.execute(
        select(Video.title, Video.metadata_titles, Video.search_term)
        .where(Video.channel_id == channel_id, Video.search_term.is_not(None))
    )).all()
    terms: dict[str, str] = {}
    for title, variants, term in rows:
        texts = [title] + ([variants[0].get("text")] if variants else [])
        for text in texts:
            if text:
                terms[text] = term
    return tuple((t, terms.get(t)) for _, t in recent if t)


def _reject_without_request(session, video, reason: str, mark: dict) -> None:
    """No rewrite or translation can fix this - reject before any Claude request (spec 0011)."""
    video.metadata_validation = {
        "status": "blocked", "hard": [reason], "warnings": [],
        "checked_at": datetime.now(timezone.utc).isoformat(), **mark,
    }
    video.state = VideoState.REJECTED
    video.claimed_at = None
    session.add(StateTransition(
        id=uuid.uuid4(), video_id=video.id, from_state=VideoState.ASSEMBLED, to_state=VideoState.REJECTED,
        reason=f"metadata_gen: no Claude request - blocked: {reason}",
    ))


async def run_metadata_gen() -> str | None:
    async with get_session() as session:
        video_id = await claim_oldest_video(
            session,
            Video.state == VideoState.ASSEMBLED,
            Video.thumbnail_path.is_not(None),
            Video.vidpulse_score.is_not(None),  # quality_gate: no metadata/review/upload without a passing VidPulse score
            Video.metadata_description.is_(None),
        )
        if video_id is None:
            return None
        video = await session.get(Video, video_id)
        channel = await get_channel(session, video.channel_id)
        # Spec 0013: a channel with a trusted concept list - its topic rules apply
        # (None = this video's concept is not on the list; OFF = no list).
        concepts = load_concepts(channel.slug)
        concept = OFF if concepts is None else find_concept(concepts, video.concept_anchor)
        if concept is None:
            # Review round 1, L-2: no rewrite or translation can fix a concept that is not on
            # the list - reject before any Claude request (spec 0011's replacement path).
            reason = "concept_anchor: not on the channel's trusted concept list"
            video.metadata_validation = {
                "status": "blocked", "hard": [reason], "warnings": [],
                "checked_at": datetime.now(timezone.utc).isoformat(), "concept": None,
            }
            video.state = VideoState.REJECTED
            video.claimed_at = None
            session.add(StateTransition(
                id=uuid.uuid4(), video_id=video.id, from_state=VideoState.ASSEMBLED,
                to_state=VideoState.REJECTED,
                reason=f"metadata_gen: no Claude request - blocked: {reason} ({video.concept_anchor!r})",
            ))
            await session.commit()
            await trigger_idea_gen_if_room(video.channel_id)
            return str(video.id)

        # Spec 0017: a channel with actor rules - the titles name the main actor, and every
        # description ends with the script's "Sources:" block.
        topic = None
        actor_rules = load_actor_rules(channel.slug) if concepts is None else None
        if actor_rules is not None:
            sources = list(video.sources or [])
            missing = []
            if not (video.main_actor or "").strip():
                missing.append("main_actor: the idea recorded no main actor")
            if len(sources) < SOURCES_MIN:
                missing.append(f"sources: {len(sources)} distinct sources, at least {SOURCES_MIN}")
            if missing:
                _reject_without_request(session, video, "; ".join(missing), {"topic": "0017"})
                await session.commit()
                await trigger_idea_gen_if_room(video.channel_id)
                return str(video.id)
            recent = await recent_long_form(session, video.channel_id, TITLE_WINDOW, exclude_id=video.id)
            topic = Topic(actor=video.main_actor, sources=tuple(sources),
                          recent_titles=tuple(t for _, t in recent if t), rules=actor_rules)

        # Spec 0024: a video with a search term - its titles lead with the term and follow no
        # template; the concept-first and actor-in-first-4 title rules no longer apply to it.
        search = None
        term = (getattr(video, "search_term", None) or "").strip()
        if term:
            search = Search(term=term,
                            recent=await _recent_titles(session, video.channel_id, video.id))
        searched = search is not None

        manifest = video.assets_manifest
        scenes = manifest["scenes"]
        video_dir = MEDIA_ROOT / str(video.id)

        # Computed before the prompt (not just before chapters, as before)
        # so the LLM can size the chapter count to the video's real
        # duration instead of a fixed "3-6" regardless of length - found
        # live: a 188s video got 6 chapters, ~31s apart, noise more than
        # navigation (prompts/metadata_gen/v1.md's Chapters rule).
        scene_starts = await _scene_start_times(video_dir, scenes)
        total_duration_s = scene_starts[-1] + await _ffprobe_duration(video_dir / scenes[-1]["audio"])
        scene_summaries = "\n".join(
            f"{i} (starts {scene_starts[i]:.0f}s): {s['narration']}" for i, s in enumerate(scenes)
        )
        specific_candidates = await _video_specific_candidates(
            (search.term if searched else None) or video.concept_anchor or video.title)
        query_candidates = await _recent_query_candidates(channel.niche)
        prompt = (
            f"Title: {video.title}\nSub-niche: {video.sub_niche}\n"
            f"Concept anchor: {video.concept_anchor}\nBrief:\n{video.brief}\n\n"
            f"{corrections_note(video)}"
            f"## Search queries specific to THIS video's concept - strongly prefer these\n"
            f"{specific_candidates or '(none returned)'}\n\n"
            f"## Broader niche search queries (less specific, fallback only)\n{query_candidates}\n\n"
            f"## Total video duration: {total_duration_s / 60:.1f} minutes\n\n"
            f"## Scenes (index (start timestamp): narration)\n{scene_summaries}\n\n"
            f"## Shorts cut - spoken narration (write shorts_title/shorts_description ABOUT this, don't reuse it)\n"
            f"{video.shorts_segment}"
            + (_search_section(search) if searched else _topic_section(topic) if topic is not None else "")
        )

        llm = LLMClient()
        # 16384, not 4096. METADATA_SCHEMA asks for a lot in one object:
        # several title variants each with a rationale, a full
        # description, a tag list, chapter labels for every scene, plus a
        # separate Shorts title and description.
        #
        # 4096 was not enough for it. Found live 2026-09-09: three models
        # in a row returned "Unterminated string starting at: line 36" and
        # "line 44" - the JSON cut off mid-string - and because a
        # truncated object cannot be repaired, each one counted as a
        # failed attempt. The job walked the whole chain and died on arq's
        # 1800s timeout without producing metadata, which is the step a
        # video passes through on its way to review.
        #
        # Matches the other large-output call in this same module.
        result_json = await llm.generate_json(
            prompt=prompt, schema=METADATA_SCHEMA, system=_system_prompt(channel.slug, searched), max_tokens=16384
        )

        chapters = _chapters(result_json, scene_starts)
        _inject_sources(result_json, concept, topic)

        # Spec 0008: a hard-limit break is sent back once; a second break
        # blocks the video at review. Nothing is cut silently. The main
        # answer is checked before it is translated, so a break never pays
        # for translations of a text about to be replaced (review r1, I-1).
        # Spec 0013: the channel's topic rules count the same way (a concept
        # that is not on the list was rejected above, before any request).
        regenerated = []
        main_breaks = hard_breaks(_fields(video, result_json, chapters, None), concept=concept, topic=topic,
                                  search=search)
        if main_breaks:
            result_json = await llm.generate_json(
                prompt=prompt + _fix_note(main_breaks),
                schema=METADATA_SCHEMA,
                system=_system_prompt(channel.slug, searched),
                max_tokens=16384,
            )
            chapters = _chapters(result_json, scene_starts)
            _inject_sources(result_json, concept, topic)
            regenerated.append("metadata")

        # Localize the actual title uploader will use (title_variants[0] -
        # see services/uploader/generator.py) + the description, into
        # LOCALIZATION_LANGUAGES. Best-effort, see _generate_localizations.
        # Spec 0013: the translator never sees the source line; it is added
        # to every translation afterwards, in English and unchanged.
        # Spec 0017: nor the "Sources:" block - added to each translation the same way.
        title, description = result_json["title_variants"][0]["text"], without_source_line(result_json["description"])
        if topic is not None:
            description = without_sources(description)
        localizations = _localized_sources(await _generate_localizations(llm, title, description), concept, topic)
        local_breaks = localization_breaks(localizations)
        dropped = []
        if local_breaks:
            localizations = _localized_sources(
                await _generate_localizations(llm, title, description, _translation_fix(local_breaks)), concept, topic
            )
            regenerated.append("localizations")
            # Still breaking after its retry: only that language goes, listed
            # as a warning - never the whole video over one translation
            # (amended at triage, review r1 M-2).
            dropped = localization_breaks(localizations)
            if dropped:
                gone = {b.field.split(".")[1] for b in dropped}
                localizations = {k: v for k, v in localizations.items() if k not in gone} or None
        validation = validate(_fields(video, result_json, chapters, localizations), concept=concept, topic=topic,
                              search=search)
        if dropped:
            validation["warnings"] += [f"{b} - language dropped" for b in dropped]
            if validation["status"] == "passed":
                validation["status"] = "warnings"

        video.metadata_titles = result_json["title_variants"]
        video.metadata_description = result_json["description"]
        video.metadata_tags = result_json["tags"]
        video.metadata_chapters = chapters
        video.shorts_title = result_json["shorts_title"]
        video.shorts_description = result_json["shorts_description"]
        video.localizations = localizations
        video.metadata_validation = validation
        video.contains_synthetic_media = True
        # Straight to PENDING_REVIEW - nothing else automated happens
        # between "metadata is ready" and "a human needs to look at it"
        # (CLAUDE.md's human review gate), so there's no reason to make
        # METADATA_READY a separate resting state that needs its own
        # trigger to advance.
        # Spec 0011, requirement 5 (supersedes 0008/AC-3's "blocked goes to
        # review"): metadata still breaking a YouTube hard limit after its one
        # regeneration rejects the video - the metadata stays stored and the
        # reason names field and limit - and the channel's next video starts.
        blocked = validation["status"] == "blocked"
        next_state = VideoState.REJECTED if blocked else VideoState.PENDING_REVIEW
        video.state = next_state
        video.claimed_at = None  # release the claim now, not after grace_seconds - see Video.claimed_at's docstring

        session.add(
            StateTransition(
                id=uuid.uuid4(),
                video_id=video.id,
                from_state=VideoState.ASSEMBLED,
                to_state=next_state,
                reason=(
                    f"metadata_gen: {len(result_json['title_variants'])} title variants, "
                    f"{len(chapters)} chapters, "
                    f"localizations={'none' if localizations is None else f'{len(localizations)} languages'}, "
                    f"metadata_validation={validation['status']}"
                    + (f" (regenerated: {', '.join(regenerated)})" if regenerated else "")
                    + (f" - blocked: {'; '.join(validation['hard'])}" if validation["hard"] else "")
                ),
            )
        )
        await session.commit()
    # This video just left the channel's production (review or rejected) -
    # start the next one now, under the spec 0011 limits (see
    # trigger_idea_gen_if_room).
    await trigger_idea_gen_if_room(video.channel_id)
    return str(video.id)
