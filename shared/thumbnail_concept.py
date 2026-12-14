"""Thumbnail concept rules and the honesty check (spec 0023, requirements 1 and 5).

A long-form idea carries its thumbnail concept: the focal subject (what the image shows), a hook
of at most 3 words with one accent word, and one of the channel's thumbnail styles
(config/channels/<slug>/look.yaml). The hook adds to the title instead of repeating it: it shares
at most one word with it, articles and prepositions not counted. `concept_refusal` says why a
concept is not usable (idea_gen refuses the idea like any other refused idea, spec 0013 rules).

The honesty check (policy guardrail 6, BR-6): every number and every declared proper name on a
variant appears verbatim in the video's script. Whether the hook is fair to the video stays the
owner's call at review.
"""

import re

MAX_HOOK_WORDS = 3
# Checked here, never as a schema maxLength: the CLI drops an answer that overshoots one (S-1).
MAX_FOCAL_CHARS = 400
MAX_SHARED_TITLE_WORDS = 1

# Not counted when comparing the hook with the title (requirement 1).
STOP_WORDS = frozenset(
    """
    a an the
    about above across after against along among around as at before behind below beneath
    beside between beyond by despite down during except for from in inside into like near of
    off on onto out outside over past per since through throughout till to toward towards
    under until up upon via with within without
    """.split()
)

_WORD = re.compile(r"[A-Za-z0-9$€£%'’.-]+")
# A number as it would be written on a thumbnail: $4B, 1.2M, 73%, 2008, 40,000.
_NUMBER = re.compile(r"[$€£]?\d[\d,.]*\s?(?:%|[kKmMbBtT]n?\b|bn\b)?")


def _clean(word: str) -> str:
    return word.strip(".,!?;:\"'’()[]").casefold()


def words(text: str) -> list[str]:
    return [w for w in (_clean(t) for t in _WORD.findall(text or "")) if w]


def content_words(text: str) -> set[str]:
    return {w for w in words(text) if w not in STOP_WORDS}


def normalize(concept) -> dict | None:
    """The concept as stored on the video, or None when it is not even shaped like one."""
    if not isinstance(concept, dict):
        return None
    out = {}
    for key in ("focal_subject", "hook", "accent_word", "style"):
        value = concept.get(key)
        if not isinstance(value, str):
            return None
        out[key] = " ".join(value.split())
    return out


def concept_refusal(concept, title: str, styles) -> str | None:
    """Why this thumbnail concept is not usable (requirement 1), or None."""
    c = normalize(concept)
    if c is None:
        return "no thumbnail concept (focal_subject, hook, accent_word, style)"
    if len(c["focal_subject"]) < 3:
        return "thumbnail concept has no focal subject"
    if len(c["focal_subject"]) > MAX_FOCAL_CHARS:
        return f"thumbnail focal subject is {len(c['focal_subject'])} characters (at most {MAX_FOCAL_CHARS}, one sentence)"
    hook_words = words(c["hook"])
    if not hook_words:
        return "thumbnail hook is empty"
    if len(hook_words) > MAX_HOOK_WORDS:
        return f"thumbnail hook has {len(hook_words)} words (at most {MAX_HOOK_WORDS})"
    accent = words(c["accent_word"])
    if len(accent) != 1:
        return "thumbnail accent must be exactly one word"
    if accent[0] not in hook_words:
        return f"thumbnail accent word {c['accent_word']!r} is not in the hook {c['hook']!r}"
    shared = content_words(c["hook"]) & content_words(title)
    if len(shared) > MAX_SHARED_TITLE_WORDS:
        return f"thumbnail hook repeats the title ({', '.join(sorted(shared))})"
    if c["style"] not in tuple(styles):
        return f"thumbnail style {c['style']!r} is not one of the channel's styles {list(styles)}"
    return None


def numbers_in(text: str) -> list[str]:
    return [m.group(0).strip().rstrip(".,") for m in _NUMBER.finditer(text or "") if m.group(0).strip()]


def _appears(token: str, script: str) -> bool:
    """`token` written in the script exactly as on the thumbnail (case aside), as a whole token."""
    pattern = r"(?<![\w$€£])" + re.escape(token) + r"(?![\w%])"
    return re.search(pattern, script, flags=re.IGNORECASE) is not None


def honesty_problems(texts, declared_names, script: str) -> list[str]:
    """Every number and declared proper name on a variant must appear verbatim in the script
    (requirement 5). `texts` is everything set in type on the variant; `declared_names` the
    proper names the variant spec says it shows (in type or as a photo). Empty = honest."""
    problems = []
    for text in texts:
        for number in numbers_in(text):
            if not _appears(number, script):
                problems.append(f"number {number!r} is not in the script")
    for name in declared_names or ():
        name = " ".join(str(name).split())
        if name and not _appears(name, script):
            problems.append(f"name {name!r} is not in the script")
    return problems
