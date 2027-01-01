"""A channel's trusted concept list and the rule "a concept is used once" (spec 0013).

The list lives in config/channels/<slug>/concepts.yaml, one entry per concept:
{name, aliases, author, work, year, area}. A channel without that file has no concept
discipline (Delta Ledger, until its own spec): every function here then answers "nothing to
enforce" and callers keep today's behaviour.

A concept counts as used for a channel when one of its published videos is mapped to it
(published_videos.concept), or one of its videos that is not REJECTED carries it
(videos.concept_anchor). Names and aliases match case-insensitively, with one leading "The "
allowed, so "the sunk cost effect" is "Sunk Cost Fallacy" when the entry lists that alias.
"""

import re
from dataclasses import dataclass
from pathlib import Path

import yaml
from sqlalchemy import select

ROOT = Path(__file__).resolve().parents[1]

# Requirement 1: the only areas an idea may come from - Mind Patterns' four, then Line Item's documents (spec 0033).
# An entry with any other area is never offered and never counts as unused.
PSYCHOLOGY_AREAS = ("decisions", "money", "work", "relationships")
AREAS = (*PSYCHOLOGY_AREAS, "paycheck", "home", "credit", "bank", "taxes", "health")

SOURCE_PREFIX = "source:"


@dataclass(frozen=True)
class Concept:
    name: str
    aliases: tuple[str, ...]
    author: str
    work: str
    year: int
    area: str
    note: str = ""  # the list's own closing note, part of the source line (spec 0033: no advice)

    @property
    def labels(self) -> tuple[str, ...]:
        return (self.name, *self.aliases)

    @property
    def citation(self) -> str:
        return f"{self.author} ({self.year}), {self.work}"

    @property
    def source_line(self) -> str:
        line = f"Source: {self.citation}"
        return f"{line}. {self.note}" if self.note else line


def concepts_path(slug: str, root: Path = ROOT) -> Path:
    return root / "config" / "channels" / slug / "concepts.yaml"


def sub_niches_path(slug: str, root: Path = ROOT) -> Path:
    return root / "config" / "channels" / slug / "sub_niches.yaml"


def load_concepts(slug: str, root: Path = ROOT) -> list[Concept] | None:
    """The channel's list, or None when the channel has no concept discipline.

    An image without config/channels/ at all is a build mistake, not "no list": it would
    silently skip every topic rule (fix round 1, N-1 - the scheduler and quality_gate images
    lacked it), so it raises."""
    path = concepts_path(slug, root)
    if not path.parent.parent.is_dir():
        raise RuntimeError(f"{path.parent.parent} is missing from this image - copy config/channels/ into it (spec 0013)")
    if not path.exists():
        return None
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return [
        Concept(
            name=str(e["name"]).strip(),
            aliases=tuple(str(a).strip() for a in (e.get("aliases") or [])),
            author=str(e["author"]).strip(),
            work=str(e["work"]).strip(),
            year=int(e["year"]),
            area=str(e["area"]).strip(),
            note=str(doc.get("note") or "").strip(),
        )
        for e in doc.get("concepts") or []
    ]


def load_sub_niches(slug: str, root: Path = ROOT) -> list[dict]:
    doc = yaml.safe_load(sub_niches_path(slug, root).read_text(encoding="utf-8"))
    return list(doc["sub_niches"])


def active_sub_niches(slug: str, root: Path = ROOT) -> list[dict]:
    return [s for s in load_sub_niches(slug, root) if not s.get("retired")]


# Review round 1, L-3: a model writes "Parkinson’s Law" or "Yerkes–Dodson Law" as often as
# the plain forms in the list.
_TYPOGRAPHIC = str.maketrans({"’": "'", "‘": "'", "ʼ": "'", "–": "-", "—": "-", "‑": "-"})


def normalize(text: str) -> str:
    """Case-folded, whitespace collapsed, typographic apostrophes and dashes folded to ' and -,
    one leading "the " dropped."""
    out = re.sub(r"\s+", " ", (text or "").translate(_TYPOGRAPHIC).strip()).casefold()
    return out[4:] if out.startswith("the ") else out


def find(concepts: list[Concept], text: str | None) -> Concept | None:
    """The entry whose name or alias is `text`, else None."""
    if not text:
        return None
    key = normalize(text)
    for concept in concepts:
        if any(normalize(label) == key for label in concept.labels):
            return concept
    return None


def title_starts_with_concept(title: str, concept: Concept) -> bool:
    """Requirement 5: "<name or alias>: <consequence>", case ignored, one leading "The " allowed."""
    text = normalize(title)
    for label in concept.labels:
        head = normalize(label) + ": "
        if text.startswith(head) and text[len(head):].strip():
            return True
    return False


def without_source_line(text: str | None) -> str:
    """The text with every "Source:" line removed - what goes to the translator, so a
    translated "Source:" line can never survive next to the list's own."""
    lines = [line for line in (text or "").splitlines() if not line.strip().casefold().startswith(SOURCE_PREFIX)]
    return "\n".join(lines).rstrip()


def with_source_line(text: str | None, concept: Concept) -> str:
    """The text with every "Source:" line the model wrote removed and the list's own line
    appended (requirement 7: the line is copied from the list, never written by the model)."""
    body = without_source_line(text)
    return f"{body}\n\n{concept.source_line}" if body else concept.source_line


def source_line_problem(text: str | None, concept: Concept) -> str | None:
    """None when `text` carries exactly the concept's source line and no other "Source:" line."""
    found = [line.strip() for line in (text or "").splitlines() if line.strip().casefold().startswith(SOURCE_PREFIX)]
    if not found:
        return "no source line"
    wrong = [line for line in found if line != concept.source_line]
    if wrong:
        return f'source line "{wrong[0]}" is not the concept\'s entry ("{concept.source_line}")'
    return None


async def used_concepts(session, channel_id, concepts: list[Concept]) -> set[str]:
    """Canonical names of the concepts this channel has used (requirement 3)."""
    from shared.models import PublishedVideo, Video, VideoState

    published = (
        await session.execute(
            select(PublishedVideo.concept).where(
                PublishedVideo.channel_id == channel_id, PublishedVideo.concept.is_not(None)
            )
        )
    ).scalars().all()
    carried = (
        await session.execute(
            select(Video.concept_anchor).where(
                Video.channel_id == channel_id,
                Video.state != VideoState.REJECTED,
                Video.concept_anchor.is_not(None),
            )
        )
    ).scalars().all()
    used = set()
    for text in [*published, *carried]:
        concept = find(concepts, text)
        if concept is not None:
            used.add(concept.name)
    return used


def unused(concepts: list[Concept], used: set[str]) -> list[Concept]:
    """Entries of the allowed areas not yet used (requirement 4's count)."""
    return [c for c in concepts if c.area in AREAS and c.name not in used]


async def concept_allows_revival(session, video) -> bool:
    """Whether a REJECTED video may come back into production (scheduler's coherence revival):
    on a channel with a concept list only when its concept is listed, in an allowed area, and
    not used by any other video (review round 1, H-1). A rejected video does not count as
    using its concept, so `used_concepts` already leaves this one out."""
    from shared.models import Channel

    channel = await session.get(Channel, video.channel_id)
    concepts = load_concepts(channel.slug) if channel is not None else None
    if concepts is None:
        return True
    concept = find(concepts, video.concept_anchor)
    if concept is None or concept.area not in AREAS:
        return False
    return concept.name not in await used_concepts(session, video.channel_id, concepts)


async def unused_concepts(session, channel_id, slug: str, root: Path = ROOT) -> list[Concept] | None:
    """None when the channel has no concept discipline."""
    concepts = load_concepts(slug, root)
    if concepts is None:
        return None
    return unused(concepts, await used_concepts(session, channel_id, concepts))
