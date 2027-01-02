"""A channel's planned ideas (spec 0035): the owner's ordered list of videos to make next.

config/channels/<slug>/planned_ideas.yaml, first entry first:

    ideas:
      - id: foxconn-wisconsin      # never reused: it marks the idea as made
        main_actor: Foxconn        # a channel with actor rules, or
        concept: Halo Effect       # a channel with a concept list: a name or alias from it
        search_term: foxconn wisconsin
        sub_niche: emsal_tarihsel
        title: working title, starts with the search term
        angle: what the video answers and where the facts are
        hook: how it opens
        evidence: why it is on the list (for the owner, never sent to Claude)

Each idea is tried once, whatever became of its video: the first state transition carries its id.
A channel without the file, or with every idea made, keeps choosing freely.
"""

from dataclasses import dataclass
from pathlib import Path

import yaml
from sqlalchemy import select

from shared.actors import repeated_actor
from shared.concepts import find
from shared.models import StateTransition, Video

ROOT = Path(__file__).resolve().parents[1]
REASON = "idea_gen: planned "


@dataclass(frozen=True)
class PlannedIdea:
    id: str
    search_term: str
    sub_niche: str
    title: str
    angle: str
    hook: str
    concept: str | None = None
    main_actor: str | None = None
    evidence: str = ""


def load_planned(slug: str, root: Path = ROOT) -> list[PlannedIdea]:
    path = root / "config" / "channels" / slug / "planned_ideas.yaml"
    if not path.exists():
        return []
    ideas = [PlannedIdea(**entry) for entry in (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("ideas") or []]
    if len({i.id for i in ideas}) != len(ideas):
        raise ValueError(f"{path}: an id is listed twice")
    return ideas


async def next_planned(session, channel_id, slug: str, unused=None, recent=None, rules=None, root: Path = ROOT) -> PlannedIdea | None:
    """The first listed idea that was never tried and that the channel's own rules allow today:
    its concept is unused, its main actor is not in the recent window. A skipped one keeps its turn."""
    ideas = load_planned(slug, root)
    if not ideas:
        return None
    reasons = (await session.execute(
        select(StateTransition.reason).join(Video, Video.id == StateTransition.video_id)
        .where(Video.channel_id == channel_id, StateTransition.reason.startswith(REASON, autoescape=True))
    )).scalars().all()
    tried = {r.removeprefix(REASON) for r in reasons}
    for idea in ideas:
        if idea.id in tried:
            continue
        if unused is not None and find(unused, idea.concept) is None:
            continue
        if rules is not None and repeated_actor(idea.main_actor or "", recent or [], rules) is not None:
            continue
        return idea
    return None


def prompt_context(idea: PlannedIdea) -> str:
    subject = f"Concept: {idea.concept}" if idea.concept else f"Main actor: {idea.main_actor}"
    return (
        "## Planned idea - the owner chose this video. Write the brief for exactly this idea; where it differs from "
        "the rotation or trend advice below, this idea wins. Every other rule stays.\n"
        f"{subject}\nSearch term: {idea.search_term}\nSub-niche: {idea.sub_niche}\nWorking title: {idea.title}\n"
        f"Angle: {idea.angle}\nHook: {idea.hook}\n"
        "The facts above are leads, not sources: name only figures a source you can name holds.\n\n"
    )
