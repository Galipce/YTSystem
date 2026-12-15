"""Spec 0024 (Requirements 4-5): a long-form title leads with the video's target search term and
follows no title template.

- Both title variants start with the target term, word for word, letter case ignored
  (Requirement 4). This replaces, for a video that has a term, the Delta Ledger rule "the main
  actor within the first 4 words" (spec 0017) and the Mind Patterns rule "<concept>: ..."
  (spec 0013). A video made before 0024 has no term and keeps those rules (plan R-7).
- Refused shapes (Requirement 5): "Why ... Quietly ...", "<Name> Said/Says ... . What/Did/Do/Does
  ...?", and the same shape as any of the channel's last 10 long-form titles - once the target
  term is removed, the first three remaining words are the same, letter case ignored. For a 0024
  video this replaces spec 0017's "no variant opens with the first 3 words of the last 15 titles"
  (plan R-8); the "quietly" ban stays.

Pure: no I/O. shared/youtube_metadata.py turns these into blocking breaks.
"""

import re

RECENT_WINDOW = 10  # Requirement 5: the channel's last 10 long-form titles
SHAPE_WORDS = 3

_TYPOGRAPHIC = str.maketrans({"’": "'", "‘": "'", "ʼ": "'", "–": "-", "—": "-", "‑": "-"})
_WORD = re.compile(r"[^\W_]+(?:['.][^\W_]+)*")
WHY_QUIETLY = re.compile(r"\bwhy\b.*\bquietly\b", re.IGNORECASE)
SAID_THEN_QUESTION = re.compile(r"\b(?:said|says)\b[^?]*?[.!:;-]\s+(?:what|did|do|does)\b[^?]*\?", re.IGNORECASE)


def _norm(text: str | None) -> str:
    return re.sub(r"\s+", " ", (text or "").translate(_TYPOGRAPHIC).strip()).casefold()


def starts_with_term(title: str | None, term: str | None) -> bool:
    """The title begins with the term as whole words, letter case ignored. An empty term never
    matches: a title cannot lead with nothing."""
    key, text = _norm(term), _norm(title)
    if not key or not text.startswith(key):
        return False
    rest = text[len(key):]
    return not rest or not rest[0].isalnum()


def _without_term(title: str | None, term: str | None) -> str:
    text = _norm(title)
    key = _norm(term)
    if key and starts_with_term(text, key):
        return text[len(key):]
    return text


def shape(title: str | None, term: str | None = None) -> tuple[str, ...]:
    """The first three words left once the term is removed from the start of the title."""
    return tuple(_WORD.findall(_without_term(title, term))[:SHAPE_WORDS])


def template_shape(title: str | None) -> str | None:
    """The name of a refused title template the title matches, else None."""
    text = (title or "").translate(_TYPOGRAPHIC)
    if WHY_QUIETLY.search(text):
        return '"Why ... Quietly ..."'
    if SAID_THEN_QUESTION.search(text):
        return '"<Name> Said/Says ... . What/Did/Do/Does ...?"'
    return None


def same_shape_as(title: str | None, term: str | None, recent: list[tuple[str, str | None]]) -> str | None:
    """The first of the channel's last 10 long-form titles with the same shape, else None.
    `recent` holds (title, that video's own term or None), newest first; the 11th and older
    never count."""
    mine = shape(title, term)
    if not mine:
        return None
    for other, other_term in recent[:RECENT_WINDOW]:
        theirs = shape(other, other_term or term)
        if theirs == mine:
            return other
    return None


def title_problems(title: str | None, term: str | None, recent: list[tuple[str, str | None]] = ()) -> list[str]:
    """Every reason this long-form title is refused (empty = accepted)."""
    problems = []
    if not starts_with_term(title, term):
        problems.append(f'does not start with the search term ("{(term or "").strip()}")')
    template = template_shape(title)
    if template:
        problems.append(f"matches the title template {template}")
    twin = same_shape_as(title, term, list(recent))
    if twin is not None:
        problems.append(f'has the same shape as a recent title ("{twin}")')
    return problems
