"""Generates one daily video brief for one channel, per the channel's highest
prompts/idea_gen/<slug>_v<n>.md. Reads real trend/policy signals + the last
N briefs (to avoid repeats) + the trusted-concept grounding list, and asks
Claude for a structured brief (CLAUDE.md section 6.1 originality intent).
"""

import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml
from sqlalchemy import select

from shared import search_demand
from shared.concepts import AREAS, PSYCHOLOGY_AREAS, Concept, active_sub_niches, load_concepts, unused_concepts
from shared.concepts import find as find_concept
from shared.actors import WINDOW as ACTOR_WINDOW
from shared.actors import load_actor_rules, recent_long_form, repeated_actor
from shared.db import get_channel, get_session
from shared.look import load_look
from shared.planned_ideas import REASON as PLANNED
from shared.planned_ideas import next_planned, prompt_context
from shared.llm_client import LLMClient
from shared.queue import enqueue_up_to, next_idea_slot, production_hold
from shared.thumbnail_concept import concept_refusal
from shared.thumbnail_concept import normalize as normalize_concept
from shared.models import (
    CompetitorInsight,
    PerformanceLesson,
    PolicyUpdate,
    PublishedVideo,
    StateTransition,
    TrendSnapshot,
    Video,
    VideoState,
)

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]

LOOKBACK = timedelta(days=7)
RECENT_BRIEFS_LIMIT = 10
PUBLISHED_TITLES_LIMIT = 200
SEARCH_ATTEMPTS = 3  # spec 0024, Requirement 3
SEARCH_TERM_MAX_WORDS = 5  # plan R-6: a company, product or event name with an optional qualifier


def _prompt_path(slug: str) -> Path:
    # The channel's highest version: a changed prompt is a new version file (docs/conventions.md,
    # spec 0013 review round 1, L-4) - Mind Patterns v2 (spec 0013), Delta Ledger v3 (spec 0017).
    folder = ROOT / "prompts" / "idea_gen"
    versions = [int(m.group(1)) for p in folder.glob(f"{slug}_v*.md")
                if (m := re.fullmatch(rf"{re.escape(slug)}_v(\d+)\.md", p.name))]
    return folder / f"{slug}_v{max(versions, default=1)}.md"


def _sources_path(slug: str) -> Path:
    return ROOT / "config" / "channels" / slug / "sources.yaml"


def _sub_niches_path(slug: str) -> Path:
    return ROOT / "config" / "channels" / slug / "sub_niches.yaml"


def _sub_niche_names(slug: str) -> list[str]:
    doc = yaml.safe_load(_sub_niches_path(slug).read_text(encoding="utf-8"))
    return [entry["name"] for entry in doc["sub_niches"]]


def _thumbnail_schema(styles: list[str]) -> dict:
    """Spec 0023, requirement 1: the thumbnail concept is born with the idea. No `maxLength`:
    the CLI returns an answer that overshoots one as empty output, so lengths are checked in
    concept_refusal, which asks again with the reason (sample run finding S-1, A-8)."""
    return {
        "type": "object",
        "properties": {
            "focal_subject": {"type": "string", "description": "One sentence: the one figure, object, scene, number or chart the image shows - no real person's face, no logo, no text."},
            "hook": {"type": "string", "description": "At most 3 words set in big type; shares at most one word with the title (articles and prepositions not counted)."},
            "accent_word": {"type": "string", "description": "Exactly one word of the hook, drawn in the accent colour."},
            "style": {"type": "string", "enum": styles, "description": "One of the channel's thumbnail styles."},
        },
        "required": ["focal_subject", "hook", "accent_word", "style"],
        "additionalProperties": False,
    }


def _thumbnail_refusal(brief: dict, styles) -> str | None:
    """Why this idea is refused for its thumbnail concept (spec 0023, requirement 1)."""
    return concept_refusal(brief.get("thumbnail"), brief.get("title") or "", styles)


def _brief_schema(slug: str, concept_names: list[str] | None = None, sub_niche_names: list[str] | None = None,
                  styles: list[str] | None = None) -> dict:
    """`concept_names` / `sub_niche_names` narrow the choice for a channel with a concept
    list (spec 0013): only its unused concepts and its non-retired sub-niches. The enum only
    helps - _refusal checks the answer, since the CLI path does not enforce enums (plan R-5)."""
    concept_anchor = {
        "type": "string",
        "maxLength": 150,
        "description": "The named psychological concept/effect/study - a short label (name + brief parenthetical), NOT an explanation. Stored in a 255-char DB column.",
    }
    extra = {}
    if concept_names is not None:
        concept_anchor = {
            "type": "string",
            "enum": concept_names,
            "description": "Exactly one concept name from the offered list, written exactly as listed.",
        }
    else:
        # Spec 0014: a channel without a concept list names its anchor's main actor - the opening
        # of the script must name it (shared/format_rules.py, requirement 4).
        extra = {"search_term": {
            "type": "string",
            "description": "The term a viewer would type into YouTube search to find this video: a company, product or event name, with an optional qualifier (e.g. \"tsmc arizona\", \"xeon\"). At most 5 words. The title starts with it.",
        }, "main_actor": {
            "type": "string",
            "maxLength": 120,
            "description": "The one company, organization or person the anchor's claim is about - a short name as the narration would say it (e.g. \"Nvidia\", \"the Federal Reserve\", \"Sam Altman\").",
        }}
    if concept_names is not None:
        extra = {"search_term": {
            "type": "string",
            "description": "The chosen concept's name as people search it on YouTube - the concept name, or one of its common names, nothing added (e.g. \"temporal discounting\"). The title starts with it.",
        }}
    return {
        "type": "object",
        "properties": {
            "sub_niche": {"type": "string", "enum": sub_niche_names or _sub_niche_names(slug), "description": "One name from config/channels/<slug>/sub_niches.yaml"},
            "concept_anchor": concept_anchor,
            "concept_source": {"type": "string", "description": "The source this concept traces to"},
            "angle": {"type": "string", "description": "Why this concept, today, framed through the sub-niche"},
            "title": {"type": "string", "description": "Working title, plain language, no clickbait"},
            "hook_direction": {"type": "string", "description": "How the first 15 seconds opens the loop"},
            "not_a_repeat_reason": {"type": "string", "description": "How this differs in substance from recent briefs"},
            "thumbnail": _thumbnail_schema(styles if styles is not None else list(load_look(slug).thumbnail.styles)),
            **extra,
        },
        "required": [
            "sub_niche",
            "concept_anchor",
            "concept_source",
            "angle",
            "title",
            "hook_direction",
            "not_a_repeat_reason",
            "thumbnail",
            *extra,
        ],
        "additionalProperties": False,
    }


async def _recent_trend_context(niche: str, limit: int = 10) -> str:
    since = datetime.now(timezone.utc) - LOOKBACK
    async with get_session() as session:
        result = await session.execute(
            select(TrendSnapshot)
            .where(TrendSnapshot.category == niche, TrendSnapshot.collected_at >= since)
            .order_by(TrendSnapshot.value.desc())
            .limit(limit)
        )
        rows = result.scalars().all()
    if not rows:
        return "(no fresh trend data this week)"
    return "\n".join(f"- {r.keyword} ({r.metric_type}={r.value:.1f})" for r in rows)


async def _recent_policy_context(limit: int = 5) -> str:
    since = datetime.now(timezone.utc) - LOOKBACK
    async with get_session() as session:
        result = await session.execute(
            select(PolicyUpdate)
            .where(PolicyUpdate.collected_at >= since)
            .order_by(PolicyUpdate.collected_at.desc())
            .limit(limit)
        )
        rows = result.scalars().all()
    if not rows:
        return "(no new platform/policy updates this week)"
    return "\n".join(f"- [{r.source}] {r.title}" for r in rows)


async def _recent_briefs_context(channel_id) -> str:
    async with get_session() as session:
        result = await session.execute(
            select(Video)
            .where(Video.channel_id == channel_id)
            .order_by(Video.created_at.desc())
            .limit(RECENT_BRIEFS_LIMIT)
        )
        rows = result.scalars().all()
    if not rows:
        return "(no prior videos yet — this is the first)"
    return "\n".join(f"- [{v.sub_niche or 'unset'}] {v.concept_anchor}: {v.title}" for v in rows if v.concept_anchor)


async def _published_titles_context(channel_id) -> str:
    """The channel's already-published videos, imported from its public page
    (spec 0007) - the database was lost with the VPS, so without these the
    briefs above would not know what the channel has already covered."""
    async with get_session() as session:
        result = await session.execute(
            select(PublishedVideo)
            .where(PublishedVideo.channel_id == channel_id)
            .order_by(PublishedVideo.published_at.desc().nulls_last())
            .limit(PUBLISHED_TITLES_LIMIT)
        )
        rows = result.scalars().all()
    if not rows:
        return "(none imported)"
    return "\n".join(f"- {v.title}" for v in rows)


async def _recent_lessons_context(channel_id, limit: int = 5) -> str:
    """performance_analyzer's structured verdicts (CLAUDE.md section 6's
    feedback loop) - real +7d-analytics-grounded lessons, not guesses."""
    async with get_session() as session:
        result = await session.execute(
            select(PerformanceLesson, Video)
            .join(Video, PerformanceLesson.video_id == Video.id)
            .where(Video.channel_id == channel_id)
            .order_by(PerformanceLesson.created_at.desc())
            .limit(limit)
        )
        rows = result.all()
    if not rows:
        return "(no performance_analyzer lessons yet — no video has reached +7d analytics)"
    return "\n".join(
        f"- [{video.sub_niche or 'unset'}] \"{video.title}\" -> {lesson.classification} "
        f"(confidence {lesson.confidence:.2f}): {lesson.suggested_action}"
        for lesson, video in rows
    )


async def _recent_competitor_patterns_context(slug: str, limit: int = 5) -> str:
    """competitor_scout's real, structural-only findings (hook type,
    beat/pacing shape, Pulse Score) from >=1M-view videos in this niche -
    never the transcript/wording, see CompetitorInsight's own docstring.
    Signal for hook/pacing *shape*, never content to imitate. Scoped to
    this channel's own sub-niches - a psychology channel's hook/pacing
    patterns aren't useful signal for an AI-economy channel's briefs."""
    sub_niche_names = _sub_niche_names(slug)
    async with get_session() as session:
        result = await session.execute(
            select(CompetitorInsight)
            .where(CompetitorInsight.status == "analyzed", CompetitorInsight.sub_niche.in_(sub_niche_names))
            .order_by(CompetitorInsight.analyzed_at.desc())
            .limit(limit)
        )
        rows = result.scalars().all()
    if not rows:
        return "(no competitor_scout insights yet)"
    return "\n".join(
        f"- [{r.sub_niche}] {r.view_count:,} views, hook type: {r.hook_type or 'unknown'}, "
        f"pulse score: {(r.pulse_score if r.pulse_score is not None else 0):.1f}, "
        f"structure: {r.structural_pattern_summary or 'n/a'}"
        for r in rows
    )


def _system_prompt(slug: str) -> str:
    prompt = _prompt_path(slug).read_text(encoding="utf-8")
    sources = _sources_path(slug).read_text(encoding="utf-8")
    sub_niches = _sub_niches_path(slug).read_text(encoding="utf-8")
    return (
        f"{prompt}\n\n---\n\n# config/channels/{slug}/sources.yaml\n\n```yaml\n{sources}\n```"
        f"\n\n---\n\n# config/channels/{slug}/sub_niches.yaml\n\n```yaml\n{sub_niches}\n```"
    )


def _offer_context(unused: list[Concept], sub_niches: list[dict]) -> str:
    """Spec 0013: the only concepts and sub-niches this idea may use."""
    concept_lines = "\n".join(f"- {c.name} [{c.area}] - {c.author} ({c.year}), {c.work}" for c in unused)
    niche_lines = "\n".join(f"- {s['name']} [{s['area']}]" for s in sub_niches)
    return (
        "## Concepts you may choose from - unused on this channel (choose exactly one, write its name exactly as listed)\n"
        f"{concept_lines}\n\n"
        "## Sub-niches you may choose from - the sub-niche must be in the same [area] as the concept\n"
        f"{niche_lines}\n\n"
    ) + ("Never pitch a clinical topic (depression, anhedonia, anxiety disorders, trauma, or any other "
         "diagnosable mental-health condition).\n\n" if any(c.area in PSYCHOLOGY_AREAS for c in unused) else "")


def _refusal(brief: dict, concepts: list[Concept], unused: list[Concept], sub_niches: list[dict]) -> str | None:
    """Why this idea is refused before any script is written (spec 0013, requirement 3)."""
    concept = find_concept(concepts, brief.get("concept_anchor"))
    if concept is None:
        return "concept not on the trusted list"
    if concept.name not in {c.name for c in unused}:
        return f"concept already used on this channel ({concept.name})" if concept.area in AREAS else f"concept outside the channel's areas ({concept.area})"
    by_name = {s["name"]: s for s in sub_niches}
    sub = by_name.get(brief.get("sub_niche"))
    if sub is None:
        return f"sub-niche retired or unknown ({brief.get('sub_niche')})"
    if sub.get("area") != concept.area:
        return f"sub-niche {sub['name']} is in area {sub.get('area')}, the concept in {concept.area}"
    return None


def _recent_actors_context(recent: list[tuple[str | None, str]]) -> str:
    """Spec 0017: the actors this idea may not use (the channel's last long-form videos)."""
    actors = list(dict.fromkeys(a for a, _ in recent if a))
    actor_lines = "\n".join(f"- {a}" for a in actors) or "(none)"
    return (
        f"## Recent main actors - the channel's last {ACTOR_WINDOW} long-form videos; your main actor must be none of these\n"
        f"{actor_lines}\n\n"
    )


def _actor_refusal(brief: dict, recent: list[tuple[str | None, str]], rules) -> str | None:
    """Why this idea is refused before any script is written (spec 0017, requirement 2)."""
    actor = (brief.get("main_actor") or "").strip()
    if not actor:
        return "no main actor named"
    repeat = repeated_actor(actor, recent, rules)
    if repeat is not None:
        return f"main actor {actor} is the same as one of the last {ACTOR_WINDOW} long-form videos ({repeat})"
    return None


def _term_refusal(brief: dict) -> str | None:
    """Spec 0024 (plan R-6): a channel without a concept list names a term of at most 5 words.
    Whether it is a company, product or event name is a prompt rule, read at VERIFY."""
    term = (brief.get("search_term") or "").strip()
    if not term:
        return "no search term named"
    words = len(term.split())
    if words > SEARCH_TERM_MAX_WORDS:
        return f"search term has {words} words (at most {SEARCH_TERM_MAX_WORDS})"
    return None


def _concept_term_refusal(brief: dict, concepts: list[Concept]) -> str | None:
    """Spec 0024 (plan R-5): on a channel with a concept list the term is the chosen concept's
    name or one of its aliases."""
    term = (brief.get("search_term") or "").strip()
    if not term:
        return "no search term named"
    chosen = find_concept(concepts, brief.get("concept_anchor"))
    if chosen is None or find_concept([chosen], term) is None:
        return f"search term {term!r} is not the concept's name or one of its names"
    return None


def _no_demand_context(terms: list[str]) -> str:
    if not terms:
        return ""
    lines = "\n".join(f"- {t}" for t in terms)
    return ("## Search terms with no search demand on YouTube - YouTube suggests nothing that starts with "
            f"them; choose a different topic and term\n{lines}\n\n")


async def _one_idea(client, slug: str, prompt: str, schema: dict, refusal, describe, hint: str) -> dict | None:
    """Today's refusal loop (specs 0013, 0017, 0023): one retry in the same trigger. None = two
    ideas refused."""
    for attempt in (1, 2):
        brief = await client.generate_json(prompt=prompt, schema=schema, system=_system_prompt(slug))
        reason = refusal(brief)
        if reason is None:
            return brief
        logger.warning("idea_gen: channel %s idea refused (attempt %d of 2): %s - %s", slug, attempt, describe(brief), reason)
        prompt += f"\n\n## Your previous idea was refused: {reason}. {hint}"
    return None


async def _hold_until_next_slot(channel_id, slug: str, now: datetime | None) -> None:
    # At most one retry per trigger; the channel then waits for its next scheduled idea slot
    # (specs 0013, 0017). Logged only - no Telegram message.
    until = next_idea_slot(now or datetime.now(timezone.utc))
    async with get_session() as session:
        row = await get_channel(session, channel_id)
        row.idea_refused_until = until
        await session.commit()
    logger.warning("idea_gen: channel %s - two ideas refused, no idea until %s", slug, until.isoformat())


async def run_idea_gen(channel_id: uuid.UUID, now: datetime | None = None) -> str | None:
    async with get_session() as session:
        # Spec 0011: two triggers can queue this channel's idea before either
        # job has created the video. With one idea job at a time (main.py),
        # checking the hold here - before any Claude request - means the
        # second job sees the first one's video and stops.
        hold = await production_hold(session, channel_id, now)
        if hold is not None:
            logger.info("idea_gen: channel %s held (%s) - no idea created", channel_id, hold)
            return None
        channel = await get_channel(session, channel_id)
        # Spec 0013: a channel with a concept list is offered only its unused concepts.
        concepts = load_concepts(channel.slug)
        unused = await unused_concepts(session, channel_id, channel.slug) if concepts is not None else None
        # Spec 0017: a channel with actor rules may not repeat a recent main actor.
        actor_rules = load_actor_rules(channel.slug) if concepts is None else None
        recent = await recent_long_form(session, channel_id, ACTOR_WINDOW, now) if actor_rules is not None else None
        # Spec 0023: the channel's thumbnail styles (look.yaml) - an idea's thumbnail concept picks one.
        styles = list(load_look(channel.slug).thumbnail.styles)
        # Spec 0035: the owner's next planned idea, when the channel has one it may use today.
        planned = await next_planned(session, channel_id, channel.slug, unused, recent, actor_rules)

    trend_context = await _recent_trend_context(channel.niche)
    policy_context = await _recent_policy_context()
    briefs_context = await _recent_briefs_context(channel_id)
    published_context = await _published_titles_context(channel_id)
    lessons_context = await _recent_lessons_context(channel_id)
    competitor_context = await _recent_competitor_patterns_context(channel.slug)

    user_prompt = (
        f"## Recent trend signals (category={channel.niche}, last 7 days)\n{trend_context}\n\n"
        f"## Recent platform/policy updates (last 7 days)\n{policy_context}\n\n"
        f"## Recent video briefs (avoid repeating these concept anchors and sub-niches)\n{briefs_context}\n\n"
        f"## Already published on this channel - do not repeat these topics\n{published_context}\n\n"
        f"## Recent performance_analyzer lessons (real +7d results from past videos - apply these, don't repeat known mistakes)\n{lessons_context}\n\n"
        f"## Recent competitor_scout structural patterns (real >=1M-view videos in this niche - hook type/pacing shape only, never content to copy)\n{competitor_context}\n\n"
        "Produce today's brief per your instructions."
    )

    client = LLMClient()
    concept = None
    # Spec 0024 (Requirements 2-3): each idea that passes today's refusals is one search attempt.
    # A term YouTube suggests (or a source that does not answer) ends the loop; after 3 failed
    # attempts the first attempt's idea is used and marked "no search demand found".
    first = None
    chosen, demand = None, search_demand.NOT_FOUND
    failed_terms: list[str] = []
    failed_concepts: set[str] = set()
    if planned is not None:
        def planned_refusal(b):
            # What the owner chose is set here, never left to the answer.
            b.update(search_term=planned.search_term, sub_niche=planned.sub_niche)
            if concepts is not None:
                b["concept_anchor"] = planned.concept
                return _refusal(b, concepts, unused, active_sub_niches(channel.slug)) or _concept_term_refusal(b, concepts) or _thumbnail_refusal(b, styles)
            b["main_actor"] = planned.main_actor
            return _term_refusal(b) or _thumbnail_refusal(b, styles)

        chosen = first = await _one_idea(
            client, channel.slug, prompt_context(planned) + user_prompt,
            _brief_schema(channel.slug, [find_concept(concepts, planned.concept).name] if concepts is not None else None,
                          [planned.sub_niche], styles),
            planned_refusal, lambda b: f"planned={planned.id}", "Keep the planned idea and fix only that.",
        )
        if chosen is None:
            logger.warning("idea_gen: channel %s - planned idea %s refused twice, choosing freely", channel.slug, planned.id)
            planned = None
        else:
            # The owner's choice stands without search demand; the review card says so.
            demand = await search_demand.check(planned.search_term)
    for search_attempt in range(1, SEARCH_ATTEMPTS + 1) if chosen is None else ():
        if concepts is None and actor_rules is None:
            brief = await _one_idea(
                client, channel.slug, _no_demand_context(failed_terms) + user_prompt,
                _brief_schema(channel.slug, styles=styles), _term_refusal,
                lambda b: f"search_term={b.get('search_term')!r}", "Name a usable search term.",
            )
        elif concepts is None:
            brief = await _one_idea(
                client, channel.slug, _recent_actors_context(recent) + _no_demand_context(failed_terms) + user_prompt,
                _brief_schema(channel.slug, styles=styles),
                lambda b: _actor_refusal(b, recent, actor_rules) or _term_refusal(b) or _thumbnail_refusal(b, styles),
                lambda b: f"main_actor={b.get('main_actor')!r}",
                "Choose a different main actor or fix the thumbnail concept.",
            )
        else:
            sub_niches = active_sub_niches(channel.slug)
            offered = [c for c in unused if c.name not in failed_concepts]
            if not offered:
                break

            def refusal(b, offered=offered, sub_niches=sub_niches):
                picked = find_concept(concepts, b.get("concept_anchor"))
                if picked is not None and picked.name in failed_concepts:
                    return f"concept {picked.name} had no search demand"
                return (_refusal(b, concepts, offered, sub_niches) or _concept_term_refusal(b, concepts)
                        or _thumbnail_refusal(b, styles))

            brief = await _one_idea(
                client, channel.slug, _offer_context(offered, sub_niches) + _no_demand_context(failed_terms) + user_prompt,
                _brief_schema(channel.slug, [c.name for c in offered], [s["name"] for s in sub_niches], styles),
                refusal, lambda b: f"concept={b.get('concept_anchor')!r} sub_niche={b.get('sub_niche')!r}",
                "Choose again from the offered lists only, with a usable thumbnail concept.",
            )
        if brief is None:
            if first is None:
                await _hold_until_next_slot(channel_id, channel.slug, now)
                return None
            break  # a later attempt found no usable idea: the first one is used (Requirement 3)
        first = first or brief
        term = brief["search_term"].strip()
        result = await search_demand.check(term)
        if result != search_demand.NOT_FOUND:
            chosen, demand = brief, result
            break
        failed_terms.append(term)
        if concepts is not None:
            failed_concepts.add(find_concept(concepts, brief["concept_anchor"]).name)
        logger.warning("idea_gen: channel %s search attempt %d of %d - no search demand for %r",
                       channel.slug, search_attempt, SEARCH_ATTEMPTS, term)
    if first is None:  # no unused concept left to offer (review round 1 L-3): hold, as two refusals do
        await _hold_until_next_slot(channel_id, channel.slug, now)
        return None
    if chosen is None:
        chosen, demand = first, search_demand.NOT_FOUND
        logger.warning("idea_gen: channel %s - no searched term in %d attempts, using the first idea (%r)",
                       channel.slug, len(failed_terms), chosen["search_term"])
    brief = chosen
    concept_source = brief["concept_source"]
    if concepts is not None:
        concept = find_concept(concepts, brief["concept_anchor"])
        brief["concept_anchor"] = concept.name
        concept_source = concept.citation

    brief_text = (
        f"Sub-niche: {brief['sub_niche']}\n"
        f"Concept source: {concept_source}\n"
        f"Angle: {brief['angle']}\n"
        f"Hook direction: {brief['hook_direction']}\n"
        f"Not a repeat because: {brief['not_a_repeat_reason']}"
    )

    video_id = uuid.uuid4()
    async with get_session() as session:
        session.add(
            Video(
                id=video_id,
                channel=channel.name,
                channel_id=channel.id,
                niche=channel.niche,
                state=VideoState.IDEA,
                title=brief["title"],
                sub_niche=brief["sub_niche"],
                concept_anchor=brief["concept_anchor"][:255],  # DB column cap - schema's maxLength=150 should keep this well clear, this is just a backstop
                main_actor=((brief.get("main_actor") or "").strip()[:120] or None) if concept is None else None,
                brief=brief_text,
                search_term=brief["search_term"].strip()[:120],
                search_demand=demand,
                # Spec 0023: NULL only for a channel without refusal rules whose answer had no usable
                # concept - that video keeps the one-thumbnail path.
                thumbnail_concept=normalize_concept(brief.get("thumbnail")) if _thumbnail_refusal(brief, styles) is None else None,
            )
        )
        session.add(
            StateTransition(
                id=uuid.uuid4(),
                video_id=video_id,
                from_state=None,
                to_state=VideoState.IDEA,
                reason=f"{PLANNED}{planned.id}" if planned is not None else "idea_gen",
            )
        )
        await session.commit()

    # Chained immediately - see script_gen's identical comment for why
    # (2026-08-23). idea_gen itself is started by shared.queue's
    # trigger_idea_gen_if_room under the spec 0011 limits (one video in
    # production per channel, daily and waiting limits) - the stages AFTER
    # it react immediately instead of waiting for their own next tick.
    # enqueue_up_to (2026-08-24): sweeps up any other IDEA backlog too,
    # not just this one video - see shared/queue.py's docstring. LLM-only
    # work, not CPU-bound, so a higher cap is safe.
    await enqueue_up_to("generate_script", "script_gen", 4, Video.state == VideoState.IDEA)
    return str(video_id)
