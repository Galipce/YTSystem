"""Spec 0024 (Requirements 2-3): is an idea's target term something people search on YouTube?

The check reads YouTube's own search suggestions for the term - the free suggestion endpoint
metadata_gen already uses (`services/metadata_gen/generator.py`), no paid search-volume tool.
A term counts as searched when one suggestion equals the term or starts with it, letter case
ignored. When the source does not answer (error, timeout, refusal), the result is
`not_checked`: that is never a failed attempt (Requirement 3).
"""

import logging
import re

import httpx

logger = logging.getLogger(__name__)

SUGGEST_URL = "https://suggestqueries.google.com/complete/search"
TIMEOUT_S = 10

FOUND, NOT_FOUND, NOT_CHECKED = "found", "not_found", "not_checked"

# The review card's words for the two cases that need the owner's eye (User experience).
CARD_TEXT = {NOT_FOUND: "no search demand found", NOT_CHECKED: "search demand not checked"}


class SuggestionsUnavailable(Exception):
    """The suggestion source did not answer usefully - an error, a timeout or a refusal."""


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip()).casefold()


def is_searched(term: str, suggestions: list[str]) -> bool:
    """One suggestion equals the term or starts with it, letter case ignored."""
    key = _norm(term)
    if not key:
        return False
    return any(_norm(s) == key or _norm(s).startswith(key) for s in suggestions)


async def fetch_suggestions(term: str, timeout: float = TIMEOUT_S) -> list[str]:
    """YouTube's search suggestions for `term` (English, US). Raises SuggestionsUnavailable."""
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(SUGGEST_URL, params={"client": "firefox", "ds": "yt", "hl": "en", "gl": "us",
                                                         "q": term})
        resp.raise_for_status()
        body = resp.json()
    except Exception as exc:  # timeout, connection error, 4xx/5xx refusal, a body that is not JSON
        raise SuggestionsUnavailable(f"{type(exc).__name__}: {exc}") from exc
    if not isinstance(body, list) or len(body) < 2 or not isinstance(body[1], list):
        raise SuggestionsUnavailable(f"unexpected answer shape: {str(body)[:100]}")
    return [str(s) for s in body[1]]


async def check(term: str, fetch=None) -> str:
    """FOUND / NOT_FOUND / NOT_CHECKED for `term`. Never raises."""
    fetch = fetch or fetch_suggestions
    try:
        suggestions = await fetch(term)
    except Exception as exc:
        logger.warning("search_demand: suggestions for %r unavailable - %s", term, exc)
        return NOT_CHECKED
    return FOUND if is_searched(term, suggestions) else NOT_FOUND
