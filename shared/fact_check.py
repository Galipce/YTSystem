"""Spec 0030 - the rules of the fact check, as pure code: what a verdict needs to count, which
sentences a correction may touch, when a failed run is tried again and what the review card shows.
The Claude requests live in services/script_gen/facts.py.

`videos.fact_check` holds: status, since (ISO, when this wait began), requests (answered ones, usable or not),
tries / next_try_at (failed runs), alerted, claims, findings (what the correction answers), corrections, changed, reason. NULL = the video
was made before the check existed.
"""

import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from difflib import SequenceMatcher

from sqlalchemy import and_, or_

from shared.format_rules import ABBREVIATIONS
from shared.models import Video, VideoState

SUPPORTED, CONTRADICTED, OUTDATED, NOT_FOUND = "supported", "contradicted", "outdated", "not_found"
VERDICTS = (SUPPORTED, CONTRADICTED, OUTDATED, NOT_FOUND)
WRONG = (CONTRADICTED, OUTDATED)

WAITING = "waiting"      # not checked yet, or a run failed
CORRECTED = "corrected"  # the script was changed: originality again, then the changed claims again
PASSED = "passed"        # the only status narration starts on
REJECTED = "rejected"

MAX_REQUESTS = 3  # answered requests per script, usable or not (owner, 2026-12-31)
TITLE_MAX = 512  # videos.title
ALERT_AFTER = timedelta(hours=24)
_RETRY_HOURS = (0.5, 1, 2, 4)
# What is checked and corrected: everything that is spoken or drawn into the video.
TEXTS = {"script": "script", "short": "shorts_segment", "title": "title", "cta": "cta_line"}


class Unusable(ValueError):
    """An answer that cannot stand as a check. It counts as a request and is asked for again."""


# --- words, sentences, figures -----------------------------------------------------------------

def _words(text: str | None) -> list[str]:
    return re.findall(r"\w+", (text or "").casefold())


def _pattern(text: str | None) -> re.Pattern | None:
    """Matches the text's words whatever the spacing, quotes, dashes and case between them; the
    punctuation touching either end is captured, for `_compose`."""
    words = re.findall(r"\w+", text or "")
    if not words:
        return None
    return re.compile(r"(?P<lead>[^\w\s]*)(?<!\w)" + r"\W+".join(map(re.escape, words)) + r"(?!\w)(?P<tail>[^\w\s]*)",
                      re.IGNORECASE)


def contains(text: str | None, part: str | None) -> bool:
    pattern = _pattern(part)
    return bool(pattern and pattern.search(text or ""))


# Unlike format_rules.first_sentence, an end may be followed by a closing quote or bracket, and a
# sentence may begin with a currency sign (review round 2, M-6).
_END = re.compile(r"[.?!]+[\"'\u201d\u2019)\]]*(?=\s+[\"'\u201c\u2018(\[]*[$\u20ac\u00a3\u00a5]?[A-Z0-9]|\s*$)")

# "in the U.S. The company grew": after an abbreviation only such a word begins a sentence ("U.S. Steel").
_STARTERS = frozenset(
    "a after all an and as at but by for he here how i if in it its no not now of on one or our she so that the their "
    "then there these they this those to today two we what when where which while who why with yet you your".split())


def _ends_here(text: str, match: re.Match) -> bool:
    if match.group() != ".":
        return True
    token = re.search(r"[\w.]+$", text[max(0, match.start() - 40):match.start()])
    word = token.group() if token else ""
    if len(word) == 1 and word.isalpha() and word.isupper() and word != "I":
        return False  # an initial
    following = text[match.end():].lstrip(" \n\t\"'(")
    begins = re.match(r"[A-Za-z]+", following)
    if word.casefold() in ABBREVIATIONS:
        return not following or bool(begins and begins.group().casefold() in _STARTERS)
    before_number = following[:1].isdigit()
    return not (word.casefold() == "no" and before_number)


def _spans(text: str | None) -> list[tuple[int, int]]:
    """Where each sentence of the text begins and ends."""
    out = []
    for block in re.finditer(r"\S(?:(?!\n\s*\n).)*", text or "", re.DOTALL):
        body, start = block.group().rstrip(), 0
        ends = [m.end() for m in _END.finditer(body) if _ends_here(body, m)]
        for end in [*ends, len(body)]:
            if body[start:end].strip():
                skipped = len(body[start:end]) - len(body[start:end].lstrip())
                out.append((block.start() + start + skipped, block.start() + end))
            start = end
    return out


def sentences(text: str | None) -> list[str]:
    return [text[a:b] for a, b in _spans(text)]


def _key(text: str) -> tuple[str, ...]:
    return tuple(_words(text))


_SMALL = {w: n for n, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen".split())}
_TENS = {w: n * 10 for n, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), start=2)}
_SCALES = {"thousand": 10**3, "million": 10**6, "billion": 10**9, "trillion": 10**12}
_SHORT_SCALES = {"k": "thousand", "m": "million", "bn": "billion", "tn": "trillion"}
_PORTIONS = frozenset({"half", "thirds", "double", "twice", "triple", "dozen"})


def _canonical(value: Decimal) -> str:
    """Without its power of a thousand: "115 to 135 billion" and "115 billion to 135 billion" name the
    same two figures. A slip of scale is the re-check's to find."""
    while value >= 1000:
        value /= 1000
    while 0 < value < 1:
        value *= 1000
    return format(value.normalize(), "f")


def figures(text: str | None, exact: bool = False) -> set[str]:
    """The figures of a text by value: "8,100", "8.1 thousand" and "eight thousand one hundred" are one
    figure; so are "2023" and "twenty twenty-three". "One" alone is mostly not a figure.
    `exact` keeps the scale: "115 million" is then not "115 billion"."""
    text = re.sub(r"\b\d+-[kq]\b", " ", (text or "").casefold())  # the 10-K, a 10-Q
    text = re.sub(r"(\d)\s?(k|m|bn|tn)\b", lambda m: f"{m[1]} {_SHORT_SCALES[m[2]]}", text)
    if exact:  # "115 to 135 billion": the scale belongs to both
        text = re.sub(r"(\d)(\s?(?:-|\u2013|\u2014|to|and|or)\s?\D?\d[\d,.]*\s(thousand|million|billion|trillion)\b)",
                      lambda m: f"{m[1]} {m[3]}{m[2]}", text)
    tokens = re.findall(r"(?<![a-z\d])\d[\d,]*(?:\.\d+)?|[a-z]+|[^\s\w-]", text)
    out: set[str] = set()
    total, current, kind = Decimal(0), None, ""

    def flush():
        nonlocal total, current, kind
        if current is not None and not (kind == "small" and total == 0 and current == 1):
            out.add(f"={format((total + current).normalize(), 'f')}" if exact else _canonical(total + current))
        total, current, kind = Decimal(0), None, ""

    i = 0
    while i < len(tokens):
        token = tokens[i]
        following = tokens[i + 1] if i + 1 < len(tokens) else ""
        i += 1
        if token[0].isdigit():
            flush()
            current, kind = Decimal(token.replace(",", "")), "digits"
        elif token in _SMALL or token in _TENS:
            value = _SMALL.get(token, _TENS.get(token))
            if kind == "scale" or (kind == "tens" and 0 < value < 10):
                current += value
            elif kind in ("tens", "small") and current in (18, 19, 20) and value >= 10:
                current = current * 100 + value  # a year as it is read: "twenty twenty-three"
            else:
                flush()
                current = Decimal(value)
            kind = "tens" if token in _TENS else "small"
        elif token == "hundred":
            current, kind = (current or 1) * Decimal(100), "scale"
        elif token in _SCALES:
            total, current, kind = total + (current or 1) * _SCALES[token], Decimal(0), "scale"
        elif token == "and" and kind == "scale" and (following in _SMALL or following in _TENS):
            continue
        elif token == "point" and current is not None and _SMALL.get(following, 10) < 10:
            digits = ""
            while i < len(tokens) and _SMALL.get(tokens[i], 10) < 10:
                digits, i = digits + str(_SMALL[tokens[i]]), i + 1
            current, kind = current + Decimal(f"0.{digits}"), "digits"
        else:
            flush()
            if token in _PORTIONS:
                out.add(token)
    flush()
    return out


_FRACTIONS = frozenset({"third", "fourth", "fifth", "sixth", "tenth", "quarter", "quarters", "fifths", "tenths"})


def _traces(text: str | None) -> set[str]:
    """Everything a corrected figure may be recognised by in another sentence. Wider than `figures`:
    a hit only puts the sentence on the re-check's list."""
    text = text or ""
    marked = " ".join(re.findall(r"(?<=[A-Za-z])\d+", text))  # FY2024, Q3
    return figures(text) | figures(text, exact=True) | figures(marked) | (set(_words(text)) & _FRACTIONS)


# --- the check's answer ------------------------------------------------------------------------

def _address(url: str | None) -> str:
    return str(url or "").split("#")[0].rstrip("/")


def _stands_in(texts: dict, part: str | None) -> bool:
    return any(contains(text, part) for text in texts.values())


def _locate(texts: dict, quote: str) -> str | None:
    """The whole sentence or sentences the quote was taken from - also when the model quoted a part,
    shortened it or misspelled it. A quote with other figures than the sentence is not from it."""
    wanted = _key(quote)
    every = [s for text in texts.values() for s in sentences(text)]
    for sentence in every:
        if _key(sentence) == wanted:
            return sentence
    pattern = _pattern(quote)
    for text in texts.values():
        match = pattern.search(text or "") if pattern else None
        if match:
            covered = [(a, b) for a, b in _spans(text) if a < match.end() and b > match.start()]
            return text[covered[0][0]:covered[-1][1]]
    best, share = None, 0.0
    for sentence in every:
        blocks = SequenceMatcher(None, wanted, _key(sentence), autojunk=False).get_matching_blocks()
        found = sum(b.size for b in blocks) / max(len(wanted), 1)
        if found > share and figures(quote) <= figures(sentence):
            best, share = sentence, found
    return best if len(wanted) >= 4 and share >= 0.8 else None


def clean(claims, found: list[dict], texts: dict, only: list[str] | None = None) -> list[dict]:
    """The model's claims with the verdicts code can stand behind. A verdict needs an address the
    searches really returned, "outdated" also a source date; without them the claim is "not found".
    `only`: the sentences this answer had to judge; without it, all of them."""
    addresses = {_address(s.get("url")) for s in found if isinstance(s, dict)}
    out = []
    for claim in claims if isinstance(claims, list) else []:
        if not isinstance(claim, dict) or not str(claim.get("quote") or "").strip():
            continue
        text = {k: str(claim.get(k) or "").strip() for k in
                ("quote", "claim", "verdict", "correct", "publisher", "url", "date")}
        if text["verdict"] not in VERDICTS:
            text["verdict"] = NOT_FOUND
        if text["verdict"] != NOT_FOUND and _address(text["url"]) not in addresses:
            text["verdict"] = NOT_FOUND
        if text["verdict"] == OUTDATED and not re.search(r"\b(19|20)\d\d\b", text["date"]):
            text["verdict"] = NOT_FOUND
        if text["verdict"] == NOT_FOUND:
            text.update(url="", publisher="", date="", correct="")
        affected = claim.get("affected") if isinstance(claim.get("affected"), list) else []
        # What the answer itself pointed at, before it is widened to whole sentences: only this may change.
        text["raw"] = [str(q) for q in (text["quote"], *affected) if _stands_in(texts, str(q))]
        text["affected"] = [s for s in (_locate(texts, str(a)) for a in affected) if s]
        if text["verdict"] in WRONG:
            quote = _locate(texts, text["quote"])
            if quote is None:
                raise Unusable(f"a wrong claim names a sentence that is not in the script: {text['quote'][:120]!r}")
            if not _stands_in(texts, text["quote"]):
                text["raw"].append(quote)
            text["quote"] = quote
        out.append(text)
    if not out and any(figures(text) for text in (only or texts.values())):
        raise Unusable("the script holds figures but the answer lists no claim")
    if out and not addresses:
        raise Unusable("the answer lists claims but no search was made")
    return out


def wrong(claims: list[dict]) -> list[dict]:
    return [c for c in claims or [] if c["verdict"] in WRONG]


# --- the correction ----------------------------------------------------------------------------

def _names(finding: dict, sentence: str) -> bool:
    """Does the finding name this sentence, as its quote or as one that rests on it?"""
    for part in (s for text in (finding["quote"], *finding["affected"]) for s in sentences(text)):
        if _key(part) == _key(sentence):
            return True
        if len(_words(part)) >= 4 and contains(sentence, part):
            return True
        if len(_words(sentence)) >= 3 and contains(part, sentence):
            return True
    return False


def _points_at(finding: dict, sentence: str) -> bool:
    return any(contains(raw, sentence) or contains(sentence, raw) for raw in finding["raw"])


def _edges(text: str) -> tuple[str, str]:
    text = text.strip()
    return re.match(r"[^\w\s]*", text).group(), re.search(r"[^\w\s]*$", text).group()


def _without(marks: str, taken: str) -> str:
    fold = str.maketrans("\u2018\u2019\u201c\u201d", "''\"\"")
    return "".join(m for m in marks if m.translate(fold) not in taken.translate(fold))


def _compose(match: re.Match, old: str, new: str) -> str:
    """`new` in the place of the match, with the marks around it once: no "$$", no "..", and a closing
    quote or full stop that `old` left out stays."""
    new = new.strip()
    if not new:
        return ""
    (old_lead, old_tail), (new_lead, new_tail) = _edges(old), _edges(new)
    tail = _without(match["tail"], old_tail + new_tail)
    if not re.search(r"[.?!]", new_tail + tail):
        tail = "".join(re.findall(r"[.?!]", match["tail"])[:1]) + tail
    return _without(match["lead"], old_lead + new_lead) + new + tail


def apply_correction(answer: dict, findings: list[dict], texts: dict) -> tuple[dict, list[dict], list[str], list[str]]:
    """(texts, corrections, sentences to check again, problems). Code makes the change: the answer only
    names sentences and their replacements, and every sentence it touches must be named by a finding."""
    if not answer.get("correctable"):
        return texts, [], [], [f"cannot be corrected: {str(answer.get('reason') or 'no reason given')[:300]}"]
    problems: list[str] = []
    done: list[dict] = []
    edits: dict[str, list[tuple[int, int, str]]] = {name: [] for name in texts}
    for item in answer.get("replacements") or []:
        old, new = str(item.get("old") or "").strip(), str(item.get("new") or "").strip()
        pattern = _pattern(old)
        if pattern is None or not _stands_in(texts, old):
            problems.append(f"the sentence to change is not in the script: {old[:120]!r}")
            continue
        # The text to change must itself be named, not only stand in a named sentence.
        named = all(any(_points_at(f, s) for f in findings) for s in sentences(old))
        size, placed, by = len(sentences(old)), [], []
        for name, text in texts.items():
            spans = _spans(text)
            for i in range(len(spans) - size + 1):
                window = spans[i:i + size]
                match = pattern.search(text, window[0][0], window[-1][1])
                if not match:
                    continue
                owners = [[f for f in findings if _names(f, text[a:b])] for a, b in window]
                if all(owners) and named:
                    placed.append((name, match.start(), match.end(), _compose(match, old, new)))
                    by += [f for group in owners for f in group if f not in by]
        if not placed:
            problems.append(f"changes a sentence no finding names: {old[:120]!r}")
            continue
        invented = figures(new) - figures(old).union(*(
            figures(f"{f['quote']} . {f['correct']} . {f['claim']} . {f['publisher']} . {f['date']}") for f in by))
        if invented:
            problems.append(f"brings figures no finding holds ({', '.join(sorted(invented))}): {new[:120]!r}")
            continue
        # Two answers for one place: the first stands, and the re-check judges the sentence.
        free = [(n, a, b, t) for n, a, b, t in placed if all(b <= x or a >= y for x, y, _ in edits[n])]
        for name, a, b, text in free:
            edits[name].append((a, b, text))
        if free:
            done.append({"old": old, "new": new, "url": by[0]["url"], "publisher": by[0]["publisher"], "date": by[0]["date"]})
    changed = dict(texts)
    for name, places in edits.items():
        for a, b, text in sorted(places, reverse=True):
            changed[name] = changed[name][:a] + text + changed[name][b:]
        if places:
            changed[name] = re.sub(r" {2,}", " ", changed[name]).strip()
    standing = {_key(s) for text in changed.values() for s in sentences(text)}
    problems += [f"still says: {f['quote'][:160]!r}" for f in findings
                 if all(_key(s) in standing for s in sentences(f["quote"]))]
    problems += [f"leaves the {name} empty" for name in ("script", "short", "title")
                 if (texts.get(name) or "").strip() and not changed[name]]
    if len(changed.get("title") or "") > TITLE_MAX:
        problems.append(f"the title is longer than {TITLE_MAX} characters")
    return changed, done, _again(texts, changed, findings, done), problems


def _again(before: dict, after: dict, findings: list[dict], done: list[dict]) -> list[str]:
    """What the re-check must read: every changed sentence, every one a finding named that still
    stands, and every one that still holds a figure the correction took out."""
    known = {_key(s) for text in before.values() for s in sentences(text)}
    doubtful = _removed(done) | _outdated(findings)
    out: dict[tuple, str] = {}
    for sentence in (s for text in after.values() for s in sentences(text)):
        if _key(sentence) not in known or any(_names(f, sentence) for f in findings) or _traces(sentence) & doubtful:
            out.setdefault(_key(sentence), sentence)
    return list(out.values())


def _removed(corrections: list[dict]) -> set[str]:
    return set().union(*(_traces(d["old"]) - _traces(d["new"]) for d in corrections))


def _outdated(findings: list[dict]) -> set[str]:
    """The figures a finding calls wrong. A correction may keep one ("115 in January, then raised to
    135"), and it is still wrong where another text says it alone (review round 3, M-11)."""
    return set().union(*(_traces(f["quote"]) - _traces(f["correct"]) for f in findings))


def unjudged(asked: list[str], again: list[dict], findings: list[dict], corrections: list[dict]
             ) -> tuple[list[dict], list[str]]:
    """What the re-check was asked about and did not settle: (claims to list as "not found" on the
    card, sentences that still hold the figure a finding took out - known wrong, never let through)."""
    removed = _removed(corrections)  # rejects; the wider set only lists, so a shared year stops nothing
    doubtful = removed | _outdated(findings)
    listed, known_wrong = [], []
    for sentence in asked:
        about = [c for c in again if contains(sentence, c["quote"]) or contains(c["quote"], sentence)]
        if any(c["verdict"] == SUPPORTED for c in about) or not (_traces(sentence) & doubtful or figures(sentence)):
            continue
        if _traces(sentence) & removed and any(_names(f, sentence) for f in findings):
            known_wrong.append(sentence)
        elif not about:
            listed.append({"quote": sentence, "claim": "", "verdict": NOT_FOUND, "correct": "", "publisher": "",
                           "url": "", "date": "", "affected": [], "note": "the second check did not judge this sentence"})
    return listed, known_wrong


def merge_recheck(before: list[dict], again: list[dict], texts: dict) -> list[dict]:
    """The claims to show after a re-check: the untouched ones as they were, the changed ones anew."""
    kept = [c for c in before if c["verdict"] not in WRONG and _stands_in(texts, c["quote"])]
    seen = {tuple(_words(c["quote"])) for c in again}
    return [c for c in kept if tuple(_words(c["quote"])) not in seen] + again


def next_try(tries: int, now: datetime) -> datetime:
    """After the n-th failed run in a row: 30 minutes, 1, 2, then every 4 hours."""
    return now + timedelta(hours=_RETRY_HOURS[min(max(tries, 1), len(_RETRY_HOURS)) - 1])


def stamp(moment: datetime) -> str:
    """UTC in one fixed format, so that two stamps compare as text in the database too."""
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def start(now: datetime) -> dict:
    return {"status": WAITING, "since": stamp(now), "requests": 0, "tries": 0, "next_try_at": None,
            "alerted": False, "claims": [], "findings": [], "corrections": [], "changed": []}


# --- which stage owns a video in ORIGINALITY_PASSED --------------------------------------------

def _status():
    return Video.fact_check["status"].as_string()


def narration_ready():
    """asset_gen may take it: the check is finished, or the video already has its narration (a
    coherence repair of an older video, plan 0030 R-10)."""
    return and_(Video.state == VideoState.ORIGINALITY_PASSED,
                or_(and_(Video.fact_check.is_not(None), _status() == PASSED), Video.assets_manifest.is_not(None)))


def check_due(now: datetime | None = None):
    """The fact check may take it now."""
    due = Video.fact_check["next_try_at"].as_string()
    return and_(
        Video.state == VideoState.ORIGINALITY_PASSED, Video.assets_manifest.is_(None), Video.script.is_not(None),
        or_(Video.fact_check.is_(None),
            and_(_status().in_((WAITING, CORRECTED)),
                 or_(due.is_(None), due <= stamp(now or datetime.now(timezone.utc))))))


def finished(video) -> bool:
    return (video.fact_check or {}).get("status") == PASSED or video.assets_manifest is not None


def pending(video) -> bool:
    return (video.state == VideoState.ORIGINALITY_PASSED and video.fact_check is not None and not finished(video))


def alert_due(video, now: datetime) -> bool:
    since = pending(video) and video.fact_check.get("since")
    return bool(since) and not video.fact_check.get("alerted") and since <= stamp(now - ALERT_AFTER)


# --- for people and for later requests ---------------------------------------------------------

def card(video) -> dict:
    """What the "Facts" section shows (spec 0030, User experience)."""
    data = getattr(video, "fact_check", None)
    if not data or data.get("status") != PASSED:
        return {"state": "not_finished" if data else "not_checked", "supported": [], "not_found": [], "corrections": []}
    claims = data.get("claims") or []
    return {
        "state": "checked",
        "supported": [c for c in claims if c["verdict"] == SUPPORTED],
        "not_found": [c for c in claims if c["verdict"] == NOT_FOUND],
        "corrections": data.get("corrections") or [],
    }


def corrections_note(video) -> str:
    """For requests that also read the title and the brief, both written before the check."""
    corrections = (getattr(video, "fact_check", None) or {}).get("corrections") or []
    if not corrections:
        return ""
    return ("## Corrected facts - the title and brief above may still hold the old version; never use it\n"
            + "\n".join(f"- wrong: {c['old']}\n  right: {c['new']}" for c in corrections) + "\n\n")
