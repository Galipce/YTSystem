"""A channel's format rules (spec 0014): long-form length, the first 30 seconds, the Shorts'
first 2 seconds.

The numbers live in config/channels/<slug>/format.yaml - `words: [min, max]` for the script
the narration reads, `minutes: [min, max]` for the narrated video and `tolerance` (the share
the narrated length may stray outside `minutes`). Every check here is code: no Claude request.

A script written under these rules carries videos.format_rules == MARK; a script without the
mark was written before deploy and is never checked (requirement 7).
"""

import math
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from shared.concepts import normalize

ROOT = Path(__file__).resolve().parents[1]

MARK = "0014"

OPENING_WORDS = 75  # the first 30 seconds, counted in words (requirement 4)
FIRST_SENTENCE_MAX = 20
SHORTS_FIRST_SENTENCE_MAX = 8

# Requirement 4: a greeting or preamble anywhere in the first 75 words.
LONG_OPENERS = (
    "welcome", "in this video", "in today's video", "today we're going to", "before we start",
    "let's dive in", "hey guys", "make sure to subscribe",
)
# Requirement 6: a filler the Short's first sentence opens with.
SHORTS_FILLERS = ("did you know", "here's why", "let me tell you", "have you ever wondered", "in this short")

# A period after one of these does not end a sentence ("U.S. Steel", "Dr. Kahneman").
ABBREVIATIONS = frozenset({
    "u.s", "u.k", "u.s.a", "e.u", "e.g", "i.e", "etc", "vs", "dr", "mr", "mrs", "ms", "prof", "st",
    "inc", "co", "corp", "ltd", "jr", "sr", "a.m", "p.m", "approx", "dept", "est",
})
# "No." is an abbreviation only before a number ("No. 1"); "The answer is no." ends a sentence.
_NUMBER_ABBREVIATIONS = frozenset({"no"})
_END = re.compile(r"[.?!]+(?=\s+[\"'“‘(\[]?[A-Z0-9]|\s*$)")
_LEADING_QUOTES = "\"'“”‘’([ "


@dataclass(frozen=True)
class Format:
    words_min: int
    words_max: int
    minutes_min: float
    minutes_max: float
    tolerance: float
    words_target: int | None = None  # spec 0027: the length to aim for, inside the range

    @property
    def seconds_bounds(self) -> tuple[float, float]:
        """Requirement 3: the narrated range in seconds, `tolerance` outside `minutes`."""
        return (round(self.minutes_min * 60 * (1 - self.tolerance), 3),
                round(self.minutes_max * 60 * (1 + self.tolerance), 3))


def format_path(slug: str, root: Path = ROOT) -> Path:
    return root / "config" / "channels" / slug / "format.yaml"


def load_format(slug: str, root: Path = ROOT) -> Format | None:
    """The channel's format rules, or None when it has no format.yaml.

    A missing config/channels/ is an image built without it, not "no rules" (spec 0013,
    fix round 1, N-1), so it raises."""
    path = format_path(slug, root)
    if not path.parent.parent.is_dir():
        raise RuntimeError(f"{path.parent.parent} is missing from this image - copy config/channels/ into it (spec 0014)")
    if not path.exists():
        return None
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    words, minutes = doc["words"], doc["minutes"]
    return Format(int(words[0]), int(words[1]), float(minutes[0]), float(minutes[1]), float(doc.get("tolerance", 0.10)),
                  int(doc["words_target"]) if doc.get("words_target") else None)


def word_count(text: str | None) -> int:
    """Whitespace-separated words of the text the narration reads (requirement 2)."""
    return len((text or "").split())


def first_sentence(text: str | None) -> str:
    """Up to the first ".", "?" or "!" followed by a space and a capital letter (or a digit, or
    an opening quote), or by the end of the text. An abbreviation or a single initial before
    the period does not end it; a decimal ("$1.2 billion") never matches at all. An initial is
    one capital letter other than "I" ("John F. Kennedy"); "So did I." ends the sentence."""
    text = (text or "").strip()
    for match in _END.finditer(text):
        if text[match.start()] == "." and match.end() - match.start() == 1:
            token = re.search(r"([\w.]+)$", text[: match.start()])
            raw = token.group(1).rstrip(".") if token else ""
            word = raw.casefold()
            before_number = text[match.end():].lstrip()[:1].isdigit()
            initial = len(raw) == 1 and raw.isalpha() and raw.isupper() and raw != "I"
            if word in ABBREVIATIONS or initial or (word in _NUMBER_ABBREVIATIONS and before_number):
                continue
        return text[: match.end()].strip()
    return text


def _contains(haystack: str, phrase: str) -> bool:
    return re.search(rf"(?<![\w']){re.escape(phrase)}(?![\w'])", haystack) is not None


def length_break(fmt: Format, words: int) -> str | None:
    if fmt.words_min <= words <= fmt.words_max:
        return None
    return f"length: {words} words, the channel's range is {fmt.words_min}-{fmt.words_max}"


def opening_breaks(script: str | None, subject_names: list[str]) -> list[str]:
    """Requirement 4. `subject_names`: the concept's name and aliases (Mind Patterns) or the
    anchor's main actor (Delta Ledger); empty = nothing to name, which breaks the rule."""
    opening = normalize(" ".join((script or "").split()[:OPENING_WORDS]))
    out = [f'opening: "{phrase}" in the first {OPENING_WORDS} words' for phrase in LONG_OPENERS
           if _contains(opening, normalize(phrase))]
    n = word_count(first_sentence(script))
    if n > FIRST_SENTENCE_MAX:
        out.append(f"opening: the first sentence has {n} words, at most {FIRST_SENTENCE_MAX}")
    names = [normalize(name) for name in subject_names if name and name.strip()]
    if not names:
        out.append("opening: no subject to name (the idea recorded no main actor)")
    elif not any(_contains(opening, name) for name in names):
        out.append(f'opening: the subject ("{subject_names[0]}") is not named in the first {OPENING_WORDS} words')
    return out


def shorts_breaks(segment: str | None) -> list[str]:
    """Requirement 6: the Short's first sentence - at most 8 words, no filler opening."""
    sentence = first_sentence(segment)
    out = []
    n = word_count(sentence)
    if n > SHORTS_FIRST_SENTENCE_MAX:
        out.append(f"shorts: the first sentence has {n} words, at most {SHORTS_FIRST_SENTENCE_MAX}")
    start = normalize(sentence.lstrip(_LEADING_QUOTES))
    for filler in SHORTS_FILLERS:
        if re.match(rf"{re.escape(normalize(filler))}(?![\w'])", start):
            out.append(f'shorts: the first sentence opens with "{filler}"')
    return out


def narrated_break(fmt: Format, seconds: float) -> str | None:
    lo, hi = fmt.seconds_bounds
    if lo <= seconds <= hi:
        return None
    return f"narrated length {_mmss(seconds, up=seconds > hi)} is outside {_mmss(lo)}-{_mmss(hi)}"


def _mmss(seconds: float, up: bool = False) -> str:
    """m:ss, with a tenth when the seconds are not whole. A length above the range rounds up and
    one below rounds down, so "5:30.1 is outside 3:09-5:30" never reads as a contradiction."""
    tenths = math.ceil(seconds * 10 - 1e-9) if up else math.floor(seconds * 10 + 1e-9)
    whole, frac = divmod(tenths, 10)
    text = f"{whole // 60}:{whole % 60:02d}"
    return f"{text}.{frac}" if frac else text


# --- Spec 0024 (Requirement 6): the strongest number or claim first --------------------------

CONCEPT_WITHIN = 40  # Mind Patterns: the concept's name within the first 40 words

# Plan R-10: what counts as a number in Delta Ledger's first sentence - digits, or one of these
# words (a hyphenated ratio such as "two-thirds" counts through its parts).
NUMBER_WORDS = frozenset({
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
    "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty",
    "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety",
    "hundred", "thousand", "million", "billion", "trillion",
    "half", "third", "thirds", "quarter", "quarters", "percent", "dozen", "double", "twice", "triple",
})

# Requirement 6 (plan R-9): the script does not open with background or history - checked at
# its first words.
BACKGROUND_OPENERS = (
    (re.compile(r"in (?:the )?\d{4}s?\b"), "In <year>"),
    (re.compile(r"back in\b"), "Back in"),
    (re.compile(r"for decades\b"), "For decades"),
    (re.compile(r"to understand\b"), "To understand"),
    (re.compile(r"let's start with\b"), "Let's start with"),
)


def has_number(sentence: str | None) -> bool:
    """A figure in digits or a spelled-out number or ratio word (plan R-10)."""
    text = (sentence or "").casefold()
    if re.search(r"\d", text):
        return True
    return any(word in NUMBER_WORDS for word in re.findall(r"[a-z]+", text))


def hook_breaks(script: str | None, concept_names: list[str] | None = None, number_first: bool = False) -> list[str]:
    """Spec 0024's opening rules, on top of opening_breaks: no background opener (both channels);
    `number_first` (Delta Ledger) - the first sentence holds a number; `concept_names` (Mind
    Patterns) - the concept's name or an alias begins within the first 40 words."""
    out = []
    start = normalize((script or "").strip().lstrip(_LEADING_QUOTES))
    for pattern, label in BACKGROUND_OPENERS:
        if pattern.match(start):
            out.append(f'opening: opens with background ("{label} ...") - lead with today\'s claim')
            break
    if number_first and not has_number(first_sentence(script)):
        out.append("opening: the first sentence states no number - lead with the claim's own figure or the one that "
                   "tests it; if the material holds none, say the claim came with zero figures")
    if concept_names is not None:
        words = (script or "").split()
        names = [n for n in concept_names if n and n.strip()]
        found = any(
            _contains(normalize(" ".join(words[:CONCEPT_WITHIN + len(name.split()) - 1])), normalize(name))
            for name in names
        )
        if not found:
            label = names[0] if names else "the concept"
            out.append(f'opening: the concept ("{label}") is not named within the first {CONCEPT_WITHIN} words')
    return out
