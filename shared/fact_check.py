"""Spec 0030 - the rules of the fact check, as pure code: what a verdict needs to count, which
sentences a correction may touch, when a failed run is tried again and what the review card shows.
The Claude requests live in services/script_gen/facts.py.

`videos.fact_check` holds: status, since (ISO, when this wait began), requests (usable answers),
tries / next_try_at (failed runs), alerted, claims, corrections, changed, reason. NULL = the video
was made before the check existed.
"""

import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, or_

from shared.format_rules import NUMBER_WORDS
from shared.models import Video, VideoState

SUPPORTED, CONTRADICTED, OUTDATED, NOT_FOUND = "supported", "contradicted", "outdated", "not_found"
VERDICTS = (SUPPORTED, CONTRADICTED, OUTDATED, NOT_FOUND)
WRONG = (CONTRADICTED, OUTDATED)

WAITING = "waiting"      # not checked yet, or a run failed
CORRECTED = "corrected"  # the script was changed: originality again, then the changed claims again
PASSED = "passed"        # the only status narration starts on
REJECTED = "rejected"

MAX_REQUESTS = 3  # check, correction, re-check (owner, 2026-12-31)
ALERT_AFTER = timedelta(hours=24)
_RETRY_HOURS = (0.5, 1, 2, 4)
# "one" is mostly not a figure ("no one"); "percent" is a unit; a "quarter" is mostly a fiscal one.
_FIGURE_WORDS = NUMBER_WORDS - {"one", "percent", "quarter", "quarters"}


class Unusable(ValueError):
    """An answer that cannot stand as a check: the run failed and is tried again."""


def _words(text: str | None) -> list[str]:
    return re.findall(r"\w+", (text or "").casefold())


def _pattern(sentence: str) -> re.Pattern | None:
    """Matches the sentence in a text whatever its spacing, quotes, dashes and case."""
    words = re.findall(r"\w+", sentence or "")
    if not words:
        return None
    tail = r"[^\w\s]*" if re.search(r"[^\w\s]\s*$", sentence) else ""
    return re.compile(r"(?<!\w)" + r"\W+".join(map(re.escape, words)) + r"(?!\w)" + tail, re.IGNORECASE)


def contains(text: str | None, sentence: str | None) -> bool:
    pattern = _pattern(sentence or "")
    return bool(pattern and pattern.search(text or ""))


def figures(text: str | None) -> set[str]:
    """Every figure in a text: digits without their thousands commas, and number words."""
    text = (text or "").casefold()
    digits = {m.replace(",", "") for m in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}
    return {d.rstrip(".") for d in digits} | (set(re.findall(r"[a-z]+", text)) & _FIGURE_WORDS)


def _address(url: str | None) -> str:
    return str(url or "").split("#")[0].rstrip("/")


def clean(claims, found: list[dict], script: str, short: str | None) -> list[dict]:
    """The model's claims with the verdicts code can stand behind. A verdict needs an address the
    searches really returned, "outdated" also a source date; without them the claim is "not found"."""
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
        text["affected"] = [str(s) for s in affected if contains(script, str(s)) or contains(short, str(s))]
        if text["verdict"] in WRONG and not (contains(script, text["quote"]) or contains(short, text["quote"])):
            raise Unusable(f"a wrong claim names a sentence that is not in the script: {text['quote'][:120]!r}")
        out.append(text)
    if not out and figures(script):
        raise Unusable("the script holds figures but the answer lists no claim")
    if out and not addresses:
        raise Unusable("the answer lists claims but no search was made")
    return out


def wrong(claims: list[dict]) -> list[dict]:
    return [c for c in claims or [] if c["verdict"] in WRONG]


def apply_correction(answer: dict, findings: list[dict], script: str, short: str | None
                     ) -> tuple[str, str | None, list[dict], list[str]]:
    """(script, short, corrections, problems). Code makes the change: the answer only names
    sentences and their replacements, and may touch only what a finding names."""
    problems: list[str] = []
    done: list[dict] = []
    if not answer.get("correctable"):
        return script, short, done, [f"cannot be corrected: {str(answer.get('reason') or 'no reason given')[:300]}"]
    new_script, new_short = script, short
    for item in answer.get("replacements") or []:
        old, new = str(item.get("old") or "").strip(), str(item.get("new") or "").strip()
        named = [f for f in findings if any(contains(s, old) or contains(old, s)
                                            for s in (f["quote"], *f["affected"]))]
        if len(_words(old)) < 3 or not named:
            problems.append(f"changes a sentence no finding names: {old[:120]!r}")
            continue
        allowed = figures(old).union(*(figures(f"{f['correct']} {f['date']}") for f in named))
        invented = figures(new) - allowed
        if invented:
            problems.append(f"brings figures no finding holds ({', '.join(sorted(invented))}): {new[:120]!r}")
            continue
        pattern = _pattern(old)
        new_script, in_script = pattern.subn(lambda _m: new, new_script or "")
        in_short = 0
        if new_short:
            new_short, in_short = pattern.subn(lambda _m: new, new_short)
        if not in_script and not in_short:
            problems.append(f"the sentence to change is not in the script: {old[:120]!r}")
            continue
        done.append({"old": old, "new": new, "url": named[0]["url"], "publisher": named[0]["publisher"]})
    for f in findings:
        if contains(new_script, f["quote"]) or contains(new_short, f["quote"]):
            problems.append(f"still says: {f['quote'][:160]!r}")
    # The Short words a claim its own way: a figure the correction took out must be gone there too.
    removed = set().union(*(figures(d["old"]) - figures(d["new"]) for d in done)) if done else set()
    left = removed & figures(new_short)
    if left:
        problems.append(f"the Short still holds a corrected figure: {', '.join(sorted(left))}")
    return new_script, new_short, done, problems


def merge_recheck(before: list[dict], again: list[dict], script: str) -> list[dict]:
    """The claims to show after a re-check: the untouched ones as they were, the changed ones anew."""
    kept = [c for c in before if c["verdict"] not in WRONG and contains(script, c["quote"])]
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
            "alerted": False, "claims": [], "corrections": [], "changed": []}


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


def _pending(video) -> bool:
    return (video.state == VideoState.ORIGINALITY_PASSED and video.fact_check is not None and not finished(video))


def waiting_for_next_try(video, now: datetime) -> bool:
    return _pending(video) and (video.fact_check.get("next_try_at") or "") > stamp(now)


def alert_due(video, now: datetime) -> bool:
    since = _pending(video) and video.fact_check.get("since")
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
