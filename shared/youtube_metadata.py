"""What YouTube receives for a video, and the rules it must meet (spec 0008).

One place for both, used by metadata_gen (validate before review), the
uploader (build the request, check again before sending) and the dashboard
(show the result). Each of those images copies `shared/`; metadata_gen
cannot import the uploader.

Hard limits (YouTube rejects the request - a break blocks the upload):
  - every title (both variants, the Short, each localized title) <= 100 characters
  - no "<" or ">" in a title or description
  - every description <= 5000 bytes, measured on the text YouTube receives
    (chapter lines, the Short's "Full video" link and #Shorts included)
  - tags <= 500 characters, counted the way YouTube counts them: a tag that
    contains a space is quoted (+2), and tags are comma-separated (+1 each)

Channel rules (the channel's metadata prompt - a break is a warning):
  - exactly 2 title variants; titles and the Short title <= 60 characters
  - 10-15 tags; 3-5 hashtags in the description
  - each variant's search keyword within the first 200 characters of the
    description (an empty keyword is reported as "no search keyword")
  - the Short title is not the long title
"""

import re
from dataclasses import dataclass
from datetime import datetime, timezone

TITLE_MAX = 100
DESCRIPTION_MAX_BYTES = 5000
TAGS_MAX = 500
FORBIDDEN = ("<", ">")

CHANNEL_TITLE_MAX = 60
TITLE_VARIANTS = 2
TAGS_MIN, TAGS_RULE_MAX = 10, 15
HASHTAGS_MIN, HASHTAGS_MAX = 3, 5
KEYWORD_WITHIN = 200

SHORT_TAGS_KEPT = 10
# YouTube video ids are always 11 characters; the Short's description is
# measured with the link it will carry once the long video exists.
PLACEHOLDER_VIDEO_ID = "X" * 11

_HASHTAG = re.compile(r"(?<![\w#])#\w+")


# --- What YouTube receives (moved unchanged from services/uploader) ---------

def chapter_lines(chapters: list[dict]) -> str:
    """YouTube auto-detects chapters from description text when it finds
    3+ ascending timestamps starting at 0:00, one per line - there's no
    separate chapters field on videos.insert."""
    lines = []
    for chapter in chapters:
        total_seconds = int(chapter["start_s"])
        hours, remainder = divmod(total_seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        timestamp = f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"
        lines.append(f"{timestamp} {chapter['label']}")
    return "\n".join(lines)


def long_title(video) -> str:
    return video.metadata_titles[0]["text"]


def _sources_split(video, description: str) -> tuple[str, str | None]:
    """Spec 0017: a description that ends with the system's "Sources:" block keeps it last -
    what the system appends goes before it. Only a video that carries sources (Delta Ledger)
    has a block; every other description is returned unchanged (byte for byte as before)."""
    if not getattr(video, "sources", None):
        return description, None
    from shared.actors import split_sources

    return split_sources(description)


def _with_block(text: str, block: str | None) -> str:
    return f"{text}\n\n{block}" if block else text


def long_description(video) -> str:
    description, block = _sources_split(video, video.metadata_description)
    if video.metadata_chapters:
        description = f"{description}\n\n{chapter_lines(video.metadata_chapters)}"
    note = (getattr(video, "owner_note", None) or "").strip()
    if note:
        # Spec 0019: the owner's note, last before the Sources block (long-form only, plan R-3).
        description = f"{description}\n\n{note}"
    credits = thumbnail_credits(video)
    if credits:
        # Spec 0023, requirement 5 (plan R-5): the credit of every variant that uses a licensed
        # photo - the owner may load variants 2-3 in Studio's Test & Compare (spec 0025: one
        # thumbnail per new video, so at most one credit).
        description = f"{description}\n\n" + "\n".join(credits)
    return _with_block(description, block)


def thumbnail_credits(video) -> list[str]:
    """One credit line per licensed photo on the video's thumbnail variants, without repeats."""
    lines = []
    for variant in getattr(video, "thumbnail_variants", None) or []:
        credit = ((variant or {}).get("credit") or "").strip()
        if credit and credit not in lines:
            lines.append(credit)
    return lines


def short_title(video) -> str:
    return video.shorts_title or (video.metadata_titles[0]["text"] if video.metadata_titles else video.title)


def short_description(video, youtube_video_id: str | None = None) -> str:
    description, block = _sources_split(video, video.shorts_description or video.shorts_segment)
    video_id = youtube_video_id if youtube_video_id is not None else video.youtube_video_id
    if video_id:
        description = f"{description}\n\nFull video: https://youtube.com/watch?v={video_id}"
    return _with_block(f"{description}\n\n#Shorts", block)


def short_tags(video) -> list[str]:
    return (video.metadata_tags or [])[:SHORT_TAGS_KEPT] + ["shorts"]


# --- Rules -------------------------------------------------------------------

@dataclass(frozen=True)
class Break:
    field: str
    rule: str

    def __str__(self) -> str:
        return f"{self.field}: {self.rule}"


def tags_length(tags: list[str]) -> int:
    """YouTube's count: a tag with a space is quoted, tags are comma-separated."""
    if not tags:
        return 0
    return sum(len(t) + (2 if " " in t else 0) for t in tags) + len(tags) - 1


def _title_breaks(field: str, text: str) -> list[Break]:
    out = []
    if len(text) > TITLE_MAX:
        out.append(Break(field, f"{len(text)} > {TITLE_MAX} characters"))
    out += [Break(field, f'contains "{c}"') for c in FORBIDDEN if c in text]
    return out


def _description_breaks(field: str, text: str) -> list[Break]:
    out = []
    size = len(text.encode("utf-8"))
    if size > DESCRIPTION_MAX_BYTES:
        out.append(Break(field, f"{size} > {DESCRIPTION_MAX_BYTES} bytes"))
    out += [Break(field, f'contains "{c}"') for c in FORBIDDEN if c in text]
    return out


def _tags_breaks(field: str, tags: list[str]) -> list[Break]:
    size = tags_length(tags)
    return [Break(field, f"{size} > {TAGS_MAX} characters")] if size > TAGS_MAX else []


# --- Topic discipline (spec 0013) ----------------------------------------------
# A channel with a trusted concept list (shared/concepts.py) adds these to the
# blocking breaks: one rewrite, then the video is rejected (spec 0011) - and the
# uploader re-checks them before sending. OFF = the channel has no list.

OFF = object()


def policy_breaks(video, concept, youtube_video_id: str | None = None) -> list[Break]:
    """Requirement 5: every long-form title variant starts with the concept;
    requirement 7: the long-form, Short and every translated description carry
    exactly the concept's source line. `concept` None = not on the list."""
    from shared.concepts import source_line_problem, title_starts_with_concept

    if concept is None:
        return [Break("concept_anchor", "not on the channel's trusted concept list")]
    out: list[Break] = []
    # Spec 0024 (Requirement 4): a video with a target search term leads with the term instead
    # (search_breaks); "<concept>: ..." applies only to videos made before 0024 (plan R-7).
    for i, variant in enumerate([] if _search_term(video) else (video.metadata_titles or [])):
        if not title_starts_with_concept(variant.get("text") or "", concept):
            out.append(Break(f"title_variants[{i}].text",
                             f'does not start with the concept - expected "{concept.name}: <what it means for the viewer>"'))
    descriptions = [
        ("description", long_description(video)),
        ("shorts_description", short_description(video, youtube_video_id or video.youtube_video_id or PLACEHOLDER_VIDEO_ID)),
    ] + [(f"localizations.{lang}.description", entry.get("description") or "")
         for lang, entry in sorted((video.localizations or {}).items())]
    for field, text in descriptions:
        problem = source_line_problem(text, concept)
        if problem:
            out.append(Break(field, problem))
    return out


@dataclass(frozen=True)
class Topic:
    """Spec 0017's rules for one video on a channel with actor rules (Delta Ledger).
    `recent_titles`: the channel's last 15 long-form titles - empty at upload (plan R-5)."""
    actor: str | None
    sources: tuple[str, ...]
    recent_titles: tuple[str, ...] = ()
    rules: object = None  # shared.actors.ActorRules


MARK_0017 = "0017"


def actor_breaks(video, topic: Topic, youtube_video_id: str | None = None) -> list[Break]:
    """Requirement 4: every long-form variant names the main actor within its first 4 words,
    no title says "quietly", no variant opens with the first 3 words of a recent title;
    requirement 5: at least 3 distinct sources, and the long-form, Short and every translated
    description end with exactly the script's "Sources:" block."""
    from shared import actors as A

    out: list[Break] = []
    openings = {A.opening(t): t for t in reversed(topic.recent_titles[:A.TITLE_WINDOW]) if A.opening(t)}
    # Spec 0024 (Requirements 4-5, plan R-8): a video with a target search term leads with the
    # term and is checked against the last 10 titles in search_breaks; the "quietly" ban stays.
    searched = bool(_search_term(video))
    for i, variant in enumerate(video.metadata_titles or []):
        field, text = f"title_variants[{i}].text", variant.get("text") or ""
        if not searched and not A.actor_in_first_words(text, topic.actor, topic.rules):
            out.append(Break(field, f'does not name the main actor ("{topic.actor}") within its first {A.ACTOR_WITHIN} words'))
        if A.has_banned_word(text):
            out.append(Break(field, f'contains "{A.BANNED_WORD}"'))
        if not searched and A.opening(text) in openings:
            out.append(Break(field, f'opens with the same {A.OPENING_WORDS} words as a recent title ("{openings[A.opening(text)]}")'))
    if A.has_banned_word(video.shorts_title):
        out.append(Break("shorts_title", f'contains "{A.BANNED_WORD}"'))
    lines = list(topic.sources)
    if len(lines) < A.SOURCES_MIN:
        out.append(Break("sources", f"{len(lines)} distinct sources, at least {A.SOURCES_MIN}"))
    descriptions = [
        ("description", long_description(video)),
        ("shorts_description", short_description(video, youtube_video_id or video.youtube_video_id or PLACEHOLDER_VIDEO_ID)),
    ] + [(f"localizations.{lang}.description", entry.get("description") or "")
         for lang, entry in sorted((video.localizations or {}).items())]
    for field, text in descriptions:
        problem = A.sources_problem(text, lines)
        if problem:
            out.append(Break(field, problem))
    return out


# --- Search-first titles (spec 0024) ---------------------------------------------


def _search_term(video) -> str | None:
    """The video's target search term; None = made before spec 0024 (old title rules)."""
    return (getattr(video, "search_term", None) or "").strip() or None


@dataclass(frozen=True)
class Search:
    """Spec 0024's title rules for one video. `recent`: the channel's last 10 long-form titles
    with each one's own term (None before 0024), newest first - empty at upload, since newer
    videos enter the window after review (as spec 0017's window, plan 0017 R-5)."""
    term: str
    recent: tuple[tuple[str, str | None], ...] = ()


MARK_0024 = "0024"


def search_breaks(video, search: Search) -> list[Break]:
    """Requirement 4: every long-form variant starts with the term; Requirement 5: no refused
    template and not the same shape as a recent title."""
    from shared.title_rules import title_problems

    out: list[Break] = []
    for i, variant in enumerate(video.metadata_titles or []):
        for problem in title_problems(variant.get("text") or "", search.term, list(search.recent)):
            out.append(Break(f"title_variants[{i}].text", problem))
    return out


def hard_breaks(video, youtube_video_id: str | None = None, include_localizations: bool = True, concept=OFF,
                topic: Topic | None = None, search: Search | None = None) -> list[Break]:
    """Everything YouTube would reject, on the text it would receive. The
    uploader leaves the translations out: a breaking language is not sent,
    it never blocks the upload (spec 0008, amended M-2). With a `concept`
    (spec 0013) the channel's topic rules are added - translations included;
    with a `topic` (spec 0017) the main actor, title and sources rules."""
    out: list[Break] = []
    if search is None and _search_term(video):
        search = Search(_search_term(video))  # at upload: the term rules are always checked again
    if search is not None:
        out += search_breaks(video, search)
    if concept is not OFF:
        out += policy_breaks(video, concept, youtube_video_id)
    if topic is not None:
        out += actor_breaks(video, topic, youtube_video_id)
    for i, variant in enumerate(video.metadata_titles or []):
        out += _title_breaks(f"title_variants[{i}].text", variant.get("text") or "")
    out += _description_breaks("description", long_description(video))
    out += _tags_breaks("tags", video.metadata_tags or [])
    out += _title_breaks("shorts_title", short_title(video))
    out += _description_breaks(
        "shorts_description", short_description(video, youtube_video_id or video.youtube_video_id or PLACEHOLDER_VIDEO_ID)
    )
    out += _tags_breaks("shorts_tags", short_tags(video))
    if include_localizations:
        out += localization_breaks(video.localizations)
    return out


def localization_breaks(localizations: dict | None) -> list[Break]:
    out: list[Break] = []
    for lang, entry in sorted((localizations or {}).items()):
        out += _title_breaks(f"localizations.{lang}.title", entry.get("title") or "")
        out += _description_breaks(f"localizations.{lang}.description", entry.get("description") or "")
    return out


def channel_warnings(video) -> list[Break]:
    out: list[Break] = []
    titles = video.metadata_titles or []
    if len(titles) != TITLE_VARIANTS:
        out.append(Break("title_variants", f"{len(titles)} variants, expected {TITLE_VARIANTS}"))
    description = video.metadata_description or ""
    opening = description[:KEYWORD_WITHIN].lower()
    for i, variant in enumerate(titles):
        text = variant.get("text") or ""
        if len(text) > CHANNEL_TITLE_MAX:
            out.append(Break(f"title_variants[{i}].text", f"{len(text)} > {CHANNEL_TITLE_MAX} characters"))
        keyword = (variant.get("keyword") or "").strip()
        if not keyword:
            out.append(Break(f"title_variants[{i}].keyword", "no search keyword"))
        elif keyword.lower() not in opening:
            out.append(Break(f"title_variants[{i}].keyword",
                             f'"{keyword}" not within the first {KEYWORD_WITHIN} characters of the description'))
    short = short_title(video) if (video.shorts_title or titles) else ""
    if video.shorts_title and len(video.shorts_title) > CHANNEL_TITLE_MAX:
        out.append(Break("shorts_title", f"{len(video.shorts_title)} > {CHANNEL_TITLE_MAX} characters"))
    if titles and short.strip().lower() == (titles[0].get("text") or "").strip().lower():
        out.append(Break("shorts_title", "same as the long title"))
    tags = video.metadata_tags or []
    if not TAGS_MIN <= len(tags) <= TAGS_RULE_MAX:
        out.append(Break("tags", f"{len(tags)} tags, expected {TAGS_MIN}-{TAGS_RULE_MAX}"))
    # Spec 0019 (review r1, L-2): the owner's note is part of the description YouTube receives.
    hashtags = len(_HASHTAG.findall(description)) + len(_HASHTAG.findall(getattr(video, "owner_note", None) or ""))
    if not HASHTAGS_MIN <= hashtags <= HASHTAGS_MAX:
        out.append(Break("description", f"{hashtags} hashtags, expected {HASHTAGS_MIN}-{HASHTAGS_MAX}"))
    return out


def validate(video, now: datetime | None = None, concept=OFF, topic: Topic | None = None,
             search: Search | None = None) -> dict:
    """The stored result: passed / warnings / blocked, with every break named.
    Under topic discipline (spec 0013) it also names the concept, so the uploader
    knows to check the topic rules again before sending; under spec 0017 it
    records "topic": "0017" for the same reason."""
    hard = [str(b) for b in hard_breaks(video, concept=concept, topic=topic, search=search)]
    warnings = [str(b) for b in channel_warnings(video)]
    status = "blocked" if hard else ("warnings" if warnings else "passed")
    result = {
        "status": status,
        "hard": hard,
        "warnings": warnings,
        "checked_at": (now or datetime.now(timezone.utc)).isoformat(),
    }
    if concept is not OFF:
        result["concept"] = concept.name if concept is not None else None
    if topic is not None:
        result["topic"] = MARK_0017
    if search is not None or _search_term(video):
        result["search"] = MARK_0024
    return result


# --- The owner's note (spec 0019) --------------------------------------------

NOTE_MAX = 200


def with_note(video, concept=OFF, topic: Topic | None = None, now: datetime | None = None) -> dict | None:
    """The stored validation once `video.owner_note` is in place (spec 0019, requirement 5).

    The note is checked like every other description line: the breaks it adds (what YouTube
    would receive with it, minus what it would receive without it) are kept apart as
    "note_hard"/"note_warnings", so a changed or emptied note replaces its own breaks and never
    touches what metadata_gen found. A video never validated (before spec 0008) stays unvalidated
    - the uploader checks its limits on the text it sends, note included."""
    stored = video.metadata_validation
    if stored is None:
        return None
    note = video.owner_note
    try:
        video.owner_note = None
        before_hard = [str(b) for b in hard_breaks(video, concept=concept, topic=topic)]
        before_warn = [str(b) for b in channel_warnings(video)]
    finally:
        video.owner_note = note
    note_hard = [b for b in (str(x) for x in hard_breaks(video, concept=concept, topic=topic)) if b not in before_hard]
    note_warn = [b for b in (str(x) for x in channel_warnings(video)) if b not in before_warn]
    old_note_hard, old_note_warn = stored.get("note_hard") or [], stored.get("note_warnings") or []
    hard = [h for h in stored.get("hard") or [] if h not in old_note_hard] + note_hard
    warnings = [w for w in stored.get("warnings") or [] if w not in old_note_warn] + note_warn
    out = {**stored, "hard": hard, "warnings": warnings,
           "status": "blocked" if hard else ("warnings" if warnings else "passed"),
           "checked_at": (now or datetime.now(timezone.utc)).isoformat()}
    out.pop("note_hard", None)
    out.pop("note_warnings", None)
    if note_hard:
        out["note_hard"] = note_hard
    if note_warn:
        out["note_warnings"] = note_warn
    return out
