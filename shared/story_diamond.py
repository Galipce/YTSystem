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


def _tokens(text: str) -> list[tuple[str, int]]:
    """(token, 0-based index of the text's own whitespace-separated word it comes from). Quotes,
    dashes and the spaces around them, the ellipsis, case and edge punctuation do not make two
    copies differ; the index still counts the script's own words."""
    text = text.replace("\u2026", "...").translate(_FOLD).casefold()
    out = []
    for index, word in enumerate(text.split()):
        for part in re.split(r"-+|\.{2,}", word):
            token = re.sub(r"^\W+|\W+$", "", part)
            if token:
                out.append((token, index))
    return out


def _find(script: list[tuple[str, int]], sentence: list[tuple[str, int]]) -> int | None:
    """0-based index of the script word the sentence starts at."""
    tokens, wanted = [t for t, _ in script], [t for t, _ in sentence]
    n = len(wanted)
    return next((script[i][1] for i in range(len(tokens) - n + 1) if tokens[i:i + n] == wanted), None)


def check(script: str | None, corners) -> dict[str, str]:
    """corner -> "" (holds) or what is wrong. Anything but a text is a missing corner, never an
    error: nothing about this field is required of the answer (plan 0028, risk 1)."""
    corners = corners if isinstance(corners, dict) else {}
    words = _tokens(script or "")
    out = {}
    for corner in CORNERS:
        value = corners.get(corner)
        sentence = _tokens(value) if isinstance(value, str) else []
        if not sentence:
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
