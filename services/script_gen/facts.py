"""Spec 0030 - the fact check between the originality gate and narration.

One run does what the video needs next: the check (and, when a claim is wrong, the one correction),
or the re-check of the corrected sentences. A corrected script goes back to SCRIPTED so that the
originality gate reads it again. A run that cannot finish leaves the video where it is and sets the
next try; it never passes as checked. No database session is open during a Claude request (B-46).
"""

import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

from services.script_gen.generator import _subject_names, format_breaks
from shared import fact_check as FC
from shared import format_rules as F
from shared.actors import load_actor_rules
from shared.concepts import load_concepts
from shared.db import claim_oldest_video, get_channel, get_session
from shared.llm_client import SEARCHED, LLMClient
from shared.models import StateTransition, Video, VideoState
from shared.queue import enqueue_up_to, trigger_idea_gen_if_room

logger = logging.getLogger(__name__)

PROMPTS = Path(__file__).resolve().parents[2] / "prompts" / "fact_check"
TIME_LIMIT_S = 360.0
# Two requests at the time limit plus the queue margin, one attempt each.
CLAIM_GRACE_SECONDS = 900

_TEXT = {"type": "string"}
_SENTENCES = {"type": "array", "items": _TEXT}


def _object(**properties) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


# `verdict` is a plain string: an answer outside an enum comes back from the CLI as "no output"
# (Known trap, plan 0025 L-1); FC.clean turns an unknown one into "not found".
CHECK_SCHEMA = _object(claims={"type": "array", "items": _object(
    quote=_TEXT, claim=_TEXT, verdict=_TEXT, correct=_TEXT, publisher=_TEXT, url=_TEXT, date=_TEXT,
    affected=_SENTENCES)})
CORRECT_SCHEMA = _object(correctable={"type": "boolean"}, reason=_TEXT,
                         replacements={"type": "array", "items": _object(old=_TEXT, new=_TEXT)})


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _prompt(name: str) -> str:
    return (PROMPTS / name).read_text(encoding="utf-8")


_HEADINGS = {"script": "Script", "short": "Short", "title": "Title drawn on screen", "cta": "Closing line, spoken last"}


def _show(texts: dict) -> str:
    return "\n\n".join(f"## {heading}\n\n{texts.get(name) or '(none)'}" for name, heading in _HEADINGS.items()) + "\n"


def _list(findings: list[dict]) -> str:
    keys = ("quote", "claim", "verdict", "correct", "publisher", "date", "affected")
    return f"```json\n{json.dumps([{k: f[k] for k in keys} for f in findings], ensure_ascii=False, indent=1)}\n```"


def _check_request(texts: dict, today: datetime, only: list[str] | None = None, findings: list[dict] | None = None) -> str:
    focus = ""
    if only:
        focus = ("## Check only these sentences\n\nThey were just changed or rest on a changed one; the rest was "
                 "checked before. Give at least one claim for every one of them that holds a figure.\n\n"
                 + "\n".join(f"- {s}" for s in only)
                 + f"\n\n## What the first check found wrong\n\n{_list(findings or [])}\n\n")
    return f"Today is {today:%Y-%m-%d}; the video is published within days.\n\n{focus}{_show(texts)}"


def _correct_request(texts: dict, findings: list[dict]) -> str:
    return f"## Findings\n\n{_list(findings)}\n\n{_show(texts)}"


class NoRequestLeft(Exception):
    """The script used its answered requests without reaching a result: it is replaced (AC-13)."""


def _need(data: dict, count: int, why: str) -> None:
    if data["requests"] + count > FC.MAX_REQUESTS:
        raise NoRequestLeft(f"{data['requests']} of {FC.MAX_REQUESTS} requests used, none left {why}")


async def _ask(client, data: dict | None, **request) -> dict:
    """One attempt, counted when it was answered - also when the answer has no usable shape."""
    try:
        answer = await client.generate_json(effort="medium", time_limit_s=TIME_LIMIT_S, attempts=1, **request)
    except ValueError as exc:  # llm_client: answered, but not in the shape asked for
        if data is not None:
            data["requests"] += 1
        raise FC.Unusable(str(exc)) from exc
    if data is not None:
        data["requests"] += 1
    return answer


async def check(client, texts: dict, now: datetime, only: list[str] | None = None, data: dict | None = None) -> list[dict]:
    """One request; the claims with the verdicts code can stand behind."""
    answer = await _ask(client, data, prompt=_check_request(texts, now, only, (data or {}).get("findings")),
                        schema=CHECK_SCHEMA, system=_prompt("check_v1.md"), web_search=True)
    return FC.clean(answer.get("claims"), answer.get(SEARCHED) or [], texts, only)


async def correct(client, texts: dict, findings: list[dict], data: dict):
    answer = await _ask(client, data, prompt=_correct_request(texts, findings), schema=CORRECT_SCHEMA,
                        system=_prompt("correct_v1.md"))
    return FC.apply_correction(answer, findings, texts)


async def _recheck(client, texts: dict, now: datetime, data: dict) -> tuple[str, str]:
    """(outcome, reason) for a corrected script. Nothing left to ask about - the wrong sentence was
    taken out and nothing rests on it - needs no request."""
    again = []
    if data["changed"]:
        _need(data, 1, "to check the correction")
        again = await check(client, texts, now, only=data["changed"], data=data)
    listed, known_wrong = FC.unjudged(data["changed"], again, data["findings"], data["corrections"])
    data["claims"] = FC.merge_recheck(data["claims"], again + listed, texts)
    if FC.wrong(again):
        return FC.REJECTED, f"still wrong after the correction - {_describe(FC.wrong(again))}"
    if known_wrong:
        return FC.REJECTED, f"still holds a corrected figure - {'; '.join(repr(s[:160]) for s in known_wrong)}"
    return FC.PASSED, f"corrected and checked again: {_counts(data['claims'])}"


def _describe(claims: list[dict]) -> str:
    return "; ".join(f"{c['verdict']}: {c['quote'][:160]!r} - {c['correct'][:160]} "
                     f"({c['publisher']}, {c['date']}, {c['url']})"
                     for c in claims)


def _counts(claims: list[dict]) -> str:
    return ", ".join(f"{sum(c['verdict'] == v for c in claims)} {v}" for v in FC.VERDICTS)


async def run_fact_check() -> str | None:
    now = _now()
    async with get_session() as session:
        video_id = await claim_oldest_video(session, FC.check_due(now), grace_seconds=CLAIM_GRACE_SECONDS)
        if video_id is None:
            return None
        video = await session.get(Video, video_id)
        slug = (await get_channel(session, video.channel_id)).slug
        texts = {name: getattr(video, column) for name, column in FC.TEXTS.items()}
        data = {**FC.start(now), **(video.fact_check or {})}
        fmt = F.load_format(slug)
        names = _subject_names(slug, video)
        concept_names = names if load_concepts(slug) is not None else None
        number_first = load_actor_rules(slug) is not None

    client = LLMClient()
    outcome, reason = None, ""
    new_texts = texts
    try:
        if data["status"] == FC.CORRECTED:
            outcome, reason = await _recheck(client, texts, now, data)
        else:
            # A run that failed after the check keeps its claims: only the correction is asked again.
            if not data["claims"]:
                _need(data, 1, "to check the script")
                data["claims"] = await check(client, texts, now, data=data)
            findings = FC.wrong(data["claims"])
            if not findings:
                outcome, reason = FC.PASSED, _counts(data["claims"])
            else:
                _need(data, 2, f"to correct it and check the correction - {_describe(findings)}")
                new_texts, done, again, problems = await correct(client, texts, findings, data)
                if not problems and fmt is not None:
                    problems = format_breaks({"script": new_texts["script"], "shorts_segment": new_texts["short"]},
                                             fmt, names, concept_names, number_first)
                if problems:
                    outcome = FC.REJECTED
                    reason = f"{_describe(findings)} - correction refused: {'; '.join(problems)}"
                else:
                    outcome, reason = FC.CORRECTED, _describe(findings)
                    data.update(findings=findings, corrections=done, changed=again, since=FC.stamp(now))
    except NoRequestLeft as exc:
        outcome, reason = FC.REJECTED, str(exc)
    except Exception as exc:  # any provider, limit or answer problem: wait and try again
        logger.warning("fact_check: %s not finished: %s", video_id, exc)
        data["tries"] += 1
        data["next_try_at"] = FC.stamp(FC.next_try(data["tries"], _now()))
        data["reason"] = str(exc)[:300]
    if outcome is not None:
        data.update(status=outcome, tries=0, next_try_at=None, reason=reason[:2000])

    async with get_session() as session:
        video = await session.get(Video, video_id, with_for_update=True)
        if video.state != VideoState.ORIGINALITY_PASSED or video.script != texts["script"]:
            logger.warning("fact_check: %s changed during the check - result dropped", video_id)
            return None
        # The scheduler may have sent the 24-hour message meanwhile.
        data["alerted"] = data["alerted"] or bool((video.fact_check or {}).get("alerted"))
        video.fact_check = data
        video.claimed_at = None
        to_state = {FC.CORRECTED: VideoState.SCRIPTED, FC.REJECTED: VideoState.REJECTED}.get(outcome, video.state)
        if outcome == FC.CORRECTED:
            for name, column in FC.TEXTS.items():
                setattr(video, column, new_texts[name])
            video.originality_score = None
        if outcome is not None:
            session.add(StateTransition(
                id=uuid.uuid4(), video_id=video.id, from_state=video.state, to_state=to_state,
                reason=f"fact_check: {outcome} - {reason}"))
        video.state = to_state
        channel_id = video.channel_id
        await session.commit()

    if outcome == FC.PASSED:
        await enqueue_up_to("generate_assets", "asset_gen", 4, FC.narration_ready())
    elif outcome == FC.CORRECTED:
        await enqueue_up_to("check_originality", "originality_gate", 3, Video.state == VideoState.SCRIPTED,
                            Video.originality_score.is_(None))
    elif outcome == FC.REJECTED:
        await trigger_idea_gen_if_room(channel_id)
    return str(video_id) if outcome is not None else None
