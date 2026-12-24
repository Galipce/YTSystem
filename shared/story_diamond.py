"""Spec 0028 - Story Diamond (after Kane Kallaway): the four things a script carries - value,
emotion, curiosity, proof. script_gen's answer copies the sentence that carries each corner; this
module checks those copies against the script. Pure code, no Claude request.

A missing corner is information for the video's history and for a rewrite that happens anyway; it
never causes a rewrite or a rejection by itself.
"""

import re

from shared.format_rules import OPENING_WORDS

CORNERS = ("value", "emotion", "curiosity", "proof")

_FOLD = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
                       "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-"})


def _words(text: str) -> list[str]:
    """The text's own whitespace-separated words, so a position is a word of the script; quotes,
    dashes, the ellipsis, case and edge punctuation do not make two copies differ."""
    text = text.replace("\u2026", "...").translate(_FOLD).casefold()
    return [re.sub(r"^\W+|\W+$", "", word) for word in text.split()]


def _find(script: list[str], sentence: list[str]) -> int | None:
    """0-based index of the script word the sentence starts at."""
    n = len(sentence)
    return next((i for i in range(len(script) - n + 1) if script[i:i + n] == sentence), None)


def check(script: str | None, corners) -> dict[str, str]:
    """corner -> "" (holds) or what is wrong. Anything but a text is a missing corner, never an
    error: nothing about this field is required of the answer (plan 0028, risk 1)."""
    corners = corners if isinstance(corners, dict) else {}
    words = _words(script or "")
    out = {}
    for corner in CORNERS:
        value = corners.get(corner)
        sentence = _words(value) if isinstance(value, str) else []
        if not any(sentence):
            out[corner] = "no sentence named"
            continue
        at = _find(words, sentence)
        if at is None:
            out[corner] = "the named sentence is not in the script"
        elif corner == "curiosity" and at >= OPENING_WORDS:
            out[corner] = f"begins at word {at + 1}, after the first {OPENING_WORDS}"
        else:
            out[corner] = ""
    return out


def missing(result: dict[str, str]) -> list[str]:
    return [f"{corner}: {problem}" for corner, problem in result.items() if problem]


def summary(result: dict[str, str]) -> str:
    """The history line's part: what holds and what does not, corner by corner."""
    return "story diamond: " + ", ".join(
        f"{corner} {'ok' if not problem else f'missing ({problem})'}" for corner, problem in result.items())
