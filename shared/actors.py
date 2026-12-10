"""Delta Ledger's topic discipline (spec 0017): one main actor per video, no recent repeat,
titles that name the actor and do not collapse into one template, and a sources block.

config/channels/<slug>/actors.yaml switches these rules on for a channel (as concepts.yaml and
calendar.yaml do for theirs). A channel without it - Mind Patterns - has no actor discipline:
`load_actor_rules` answers None and callers keep today's behaviour.

    same_actor:            # requirement 1: further names the owner declares the same actor
      - [Google, Alphabet]
    overrides:             # requirement 3: owner's corrections, <youtube_video_id>: <actor> | none
      abcdefghijk: Nvidia

Every check here is code: no Claude request.
"""

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import yaml
from sqlalchemy import select

ROOT = Path(__file__).resolve().parents[1]

NONE = "none"
WINDOW = 8          # requirement 2: the last 8 long-form videos
TITLE_WINDOW = 15   # requirement 4: the last 15 long-form titles
ACTOR_WITHIN = 4    # requirement 4: the actor within a title's first 4 words
OPENING_WORDS = 3   # requirement 4: a title's first 3 words
SOURCES_MIN = 3     # requirement 5
SOURCES_HEADER = "Sources:"
BANNED_WORD = "quietly"

# Requirement 1: one trailing corporate suffix is ignored.
SUFFIXES = frozenset({"inc", "corp", "corporation", "co", "company", "ltd", "llc", "plc", "group", "holdings"})

# Pipeline states that count as "in production, in review, approved" (requirement 2).
_PENDING_STATES = ("IDEA", "SCRIPTED", "ORIGINALITY_PASSED", "ASSETS_READY", "ASSEMBLED", "METADATA_READY",
                   "PENDING_REVIEW", "APPROVED")
_PUBLIC_STATES = ("PUBLISHED", "ANALYZED")

_TYPOGRAPHIC = str.maketrans({"’": "'", "‘": "'", "ʼ": "'", "–": "-", "—": "-", "‑": "-"})
# Dropped inside a word, so "U.S." is "us" and "AT&T" is "att"; every other non-word
# character separates words ("Coca-Cola" = "Coca Cola").
_JOINERS = str.maketrans("", "", "'.&")
_WORD = re.compile(r"[^\W_]+")
_POSSESSIVE = re.compile(r"'s\b")


@dataclass(frozen=True)
class ActorRules:
    groups: tuple[frozenset[str], ...] = ()          # actor keys the owner declared the same actor
    overrides: dict[str, str | None] = field(default_factory=dict)  # youtube_video_id -> actor | None


def actors_path(slug: str, root: Path = ROOT) -> Path:
    return root / "config" / "channels" / slug / "actors.yaml"


def load_actor_rules(slug: str, root: Path = ROOT) -> ActorRules | None:
    """The channel's rules, or None when it has no actor discipline.

    A missing config/channels/ is an image built without it, not "no rules" (spec 0013,
    fix round 1, N-1), so it raises."""
    path = actors_path(slug, root)
    if not path.parent.parent.is_dir():
        raise RuntimeError(f"{path.parent.parent} is missing from this image - copy config/channels/ into it (spec 0017)")
    if not path.exists():
        return None
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    groups = []
    for names in doc.get("same_actor") or []:
        keys = frozenset(k for k in (actor_key(str(n)) for n in names or []) if k)
        if len(keys) > 1:
            groups.append(keys)
    overrides = {}
    for video_id, actor in (doc.get("overrides") or {}).items():
        text = "" if actor is None else str(actor).strip()
        overrides[str(video_id)] = None if not text or text.casefold() == NONE else text[:120]
    return ActorRules(tuple(groups), overrides)


# --- Matching (requirement 1) -------------------------------------------------------------

def _words(text: str | None, possessive: bool = False) -> list[str]:
    """Case-folded words; apostrophes, periods and "&" dropped inside a word, every other
    punctuation mark a separator. `possessive` drops a trailing "'s" first ("Nvidia's")."""
    folded = (text or "").translate(_TYPOGRAPHIC).casefold()
    if possessive:
        folded = _POSSESSIVE.sub("", folded)
    return _WORD.findall(folded.translate(_JOINERS))


def _key_words(name: str | None) -> list[str]:
    words = _words(name, possessive=True)
    if len(words) > 1 and words[0] == "the":
        words = words[1:]
    if len(words) > 1 and words[-1] in SUFFIXES:
        words = words[:-1]
    return words


def actor_key(name: str | None) -> str:
    """Requirement 1: letter case, punctuation, one leading "The" and one trailing corporate
    suffix ignored. "NVIDIA Corp." / "Nvidia" / "The Nvidia Corporation" -> "nvidia"."""
    return " ".join(_key_words(name))


def _aliases(name: str | None, rules: ActorRules | None) -> set[str]:
    key = actor_key(name)
    if not key:
        return set()
    out = {key}
    for group in (rules.groups if rules else ()):
        if key in group:
            out |= group
    return out


def same_actor(a: str | None, b: str | None, rules: ActorRules | None = None) -> bool:
    """One actor after requirement 1's matching, or named together in the owner's list.
    An empty name ("no single actor") is never the same as anything."""
    keys = _aliases(a, rules)
    return bool(keys) and actor_key(b) in keys


# --- Titles (requirement 4) ---------------------------------------------------------------

def actor_in_first_words(title: str | None, actor: str | None, rules: ActorRules | None = None,
                         within: int = ACTOR_WITHIN) -> bool:
    """The actor (or a name the owner declared the same) starts within the title's first
    `within` words, matched as in requirement 1 ("Why Nvidia's ..." names Nvidia)."""
    words = _words(title, possessive=True)
    for key in _aliases(actor, rules):
        name = key.split()
        # A suffix written in the title ("Nvidia Corp.") is part of the words after the name.
        for start in range(min(within, len(words))):
            if words[start:start + len(name)] == name:
                return True
    return False


def opening(title: str | None, n: int = OPENING_WORDS) -> str:
    """The title's first `n` words, letter case and punctuation ignored."""
    return " ".join(_words(title)[:n])


def has_banned_word(text: str | None) -> bool:
    """Requirement 4: the word "quietly", any letter case."""
    return BANNED_WORD in _words(text)


# --- Sources (requirement 5) --------------------------------------------------------------

def source_lines(items) -> list[str]:
    """One line per distinct source, "publisher, document", in the script's order. Two items
    with the same publisher and the same document (case and punctuation ignored) count once;
    an item missing either part is no source."""
    seen, out = set(), []
    for item in items or []:
        if isinstance(item, dict):
            publisher = " ".join(str(item.get("publisher") or "").split())
            document = " ".join(str(item.get("document") or "").split())
        else:
            publisher, _, document = " ".join(str(item or "").split()).partition(", ")
        key = (" ".join(_words(publisher)), " ".join(_words(document)))
        if not key[0] or not key[1] or key in seen:
            continue
        seen.add(key)
        out.append(f"{publisher}, {document}")
    return out


def sources_block(lines: list[str]) -> str:
    return SOURCES_HEADER + "\n" + "\n".join(lines)


def _is_header(line: str) -> bool:
    return line.strip().casefold() == SOURCES_HEADER.casefold()


def split_sources(text: str | None) -> tuple[str, str | None]:
    """(text before the final "Sources:" block, the block) - the block is everything from the
    last "Sources:" line to the end. No such line: (text, None), the text unchanged."""
    text = text or ""
    lines = text.split("\n")
    for i in range(len(lines) - 1, -1, -1):
        if _is_header(lines[i]):
            return "\n".join(lines[:i]).rstrip(), "\n".join(lines[i:]).strip()
    return text, None


def without_sources(text: str | None) -> str:
    """The text with every "Sources:" block removed (what the translator sees, and what the
    model wrote before the system adds its own)."""
    body = text or ""
    while True:
        body, block = split_sources(body)
        if block is None:
            return body.rstrip()


def with_sources(text: str | None, lines: list[str]) -> str:
    """The text with any block the model wrote removed and the script's own block last."""
    body = without_sources(text)
    block = sources_block(lines)
    return f"{body}\n\n{block}" if body else block


def sources_problem(text: str | None, lines: list[str]) -> str | None:
    """None when `text` ends with exactly the script's block and carries no other."""
    count = sum(1 for line in (text or "").split("\n") if _is_header(line))
    if count == 0:
        return "no Sources block"
    if count > 1:
        return f"{count} Sources blocks, expected one"
    _, block = split_sources(text)
    if block != sources_block(lines):
        return "the Sources block is not the script's list"
    return None


# --- The window (requirement 2) -----------------------------------------------------------

def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _state(video) -> str:
    return video.state.value if hasattr(video.state, "value") else str(video.state)


def _pipeline_title(video) -> str:
    titles = video.metadata_titles or []
    if titles and (titles[0].get("text") or "").strip():
        return titles[0]["text"]
    return video.title or ""


async def recent_long_form(session, channel_id, n: int, now: datetime | None = None,
                           exclude_id=None) -> list[tuple[str | None, str]]:
    """The channel's last `n` long-form videos as [(main actor | None, title)], newest first.

    First the videos not yet public - in production, in review, approved, or uploaded with a
    publish time still ahead (a REJECTED video never counts) - the not-yet-uploaded ones before
    the scheduled ones, each newest first. Then the public ones - imported long-form rows
    (published_videos, a row with no kind yet counts as long-form) and pipeline uploads already
    public, one entry per YouTube id - by publish date, newest first. A Short is never an entry:
    it shares its own long-form video's row (requirement 2). Unmapped published rows and "no
    single actor" carry None, which never counts as a repeat."""
    from shared.models import PublishedVideo, Video, VideoState

    now = _aware(now) or datetime.now(timezone.utc)
    videos = (await session.execute(
        select(Video).where(Video.channel_id == channel_id, Video.state != VideoState.REJECTED)
    )).scalars().all()

    building, scheduled, public = [], [], {}
    for v in videos:
        if exclude_id is not None and v.id == exclude_id:
            continue
        state = _state(v)
        at = _aware(v.scheduled_publish_at)
        if state in _PENDING_STATES:
            building.append(v)
        elif state == "UPLOADED" and (at is None or at > now):
            scheduled.append(v)
        elif state == "UPLOADED" or state in _PUBLIC_STATES:
            key = v.youtube_video_id or f"pipeline:{v.id}"
            public[key] = (at or _aware(v.uploaded_at), v.main_actor, _pipeline_title(v))

    rows = (await session.execute(
        select(PublishedVideo).where(PublishedVideo.channel_id == channel_id)
    )).scalars().all()
    for row in rows:
        if row.kind == "short":
            continue
        mapped = row.main_actor if row.main_actor_mapped_by is not None else None
        if row.youtube_video_id in public:
            # The pipeline's own actor, unless the owner corrected it.
            at, actor, _ = public[row.youtube_video_id]
            if row.main_actor_mapped_by == "owner" or actor is None:
                actor = mapped
            public[row.youtube_video_id] = (_aware(row.published_at) or at, actor, row.title)
        else:
            public[row.youtube_video_id] = (_aware(row.published_at), mapped, row.title)

    oldest = datetime.min.replace(tzinfo=timezone.utc)
    building.sort(key=lambda v: _aware(v.created_at) or oldest, reverse=True)
    scheduled.sort(key=lambda v: _aware(v.scheduled_publish_at) or oldest, reverse=True)
    ordered = [(v.main_actor, _pipeline_title(v)) for v in (*building, *scheduled)]
    ordered += [(actor, title) for at, actor, title in
                sorted(public.values(), key=lambda e: e[0] or oldest, reverse=True)]
    return ordered[:n]


def repeated_actor(actor: str | None, recent: list[tuple[str | None, str]],
                   rules: ActorRules | None) -> str | None:
    """The recent entry's actor that `actor` repeats, else None."""
    for other, _ in recent:
        if other and same_actor(actor, other, rules):
            return other
    return None
