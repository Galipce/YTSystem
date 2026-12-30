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


def _check_request(script: str, short: str | None, today: datetime, only: list[str] | None = None) -> str:
    focus = ""
    if only:
        focus = ("## Check only these sentences\n\nThey were just changed; the rest was checked before.\n\n"
                 + "\n".join(f"- {s}" for s in only) + "\n\n")
    return (f"Today is {today:%Y-%m-%d}; the video is published within days.\n\n{focus}"
            f"## Script\n\n{script}\n\n## Short\n\n{short or '(none)'}\n")


def _correct_request(script: str, short: str | None, findings: list[dict]) -> str:
    keys = ("quote", "claim", "verdict", "correct", "publisher", "date", "affected")
    listed = json.dumps([{k: f[k] for k in keys} for f in findings], ensure_ascii=False, indent=1)
    return (f"## Findings\n\n```json\n{listed}\n```\n\n"
            f"## Script\n\n{script}\n\n## Short\n\n{short or '(none)'}\n")


async def check(client, script: str, short: str | None, now: datetime, only: list[str] | None = None) -> list[dict]:
    """One request; the claims with the verdicts code can stand behind."""
    answer = await client.generate_json(
        prompt=_check_request(script, short, now, only), schema=CHECK_SCHEMA, system=_prompt("check_v1.md"),
        effort="medium", time_limit_s=TIME_LIMIT_S, web_search=True, attempts=1)
    return FC.clean(answer.get("claims"), answer.get(SEARCHED) or [], "\n".join(only) if only else script, short)


async def correct(client, script: str, short: str | None, findings: list[dict]):
    answer = await client.generate_json(
        prompt=_correct_request(script, short, findings), schema=CORRECT_SCHEMA, system=_prompt("correct_v1.md"),
        effort="medium", time_limit_s=TIME_LIMIT_S, attempts=1)
    return FC.apply_correction(answer, findings, script, short)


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
        script, short = video.script, video.shorts_segment
        data = {**FC.start(now), **(video.fact_check or {})}
        fmt = F.load_format(slug)
        names = _subject_names(slug, video)
        concept_names = names if load_concepts(slug) is not None else None
        number_first = load_actor_rules(slug) is not None

    client = LLMClient()
    outcome, reason = None, ""
    new_script, new_short = script, short
    try:
        if data["status"] == FC.CORRECTED:
            again = await check(client, script, short, now, only=data["changed"])
            data["requests"] += 1
            data["claims"] = FC.merge_recheck(data["claims"], again, script)
            if FC.wrong(again):
                outcome, reason = FC.REJECTED, f"still wrong after the correction - {_describe(FC.wrong(again))}"
            else:
                outcome, reason = FC.PASSED, f"corrected and checked again: {_counts(data['claims'])}"
        else:
            # A run that failed after the check keeps its claims: only the correction is asked again.
            if not data["claims"]:
                data["claims"] = await check(client, script, short, now)
                data["requests"] += 1
            findings = FC.wrong(data["claims"])
            if not findings:
                outcome, reason = FC.PASSED, _counts(data["claims"])
            else:
                new_script, new_short, done, problems = await correct(client, script, short, findings)
                data["requests"] += 1
                if not problems and fmt is not None:
                    problems = format_breaks({"script": new_script, "shorts_segment": new_short}, fmt, names,
                                             concept_names, number_first)
                if problems:
                    outcome = FC.REJECTED
                    reason = f"{_describe(findings)} - correction refused: {'; '.join(problems)}"
                else:
                    outcome, reason = FC.CORRECTED, _describe(findings)
                    data.update(corrections=done, changed=[c["new"] for c in done], since=FC.stamp(now))
    except Exception as exc:  # any provider, limit or answer problem: wait and try again
        logger.warning("fact_check: %s not finished: %s", video_id, exc)
        data["tries"] += 1
        data["next_try_at"] = FC.stamp(FC.next_try(data["tries"], _now()))
        data["reason"] = str(exc)[:300]
    else:
        data.update(status=outcome, tries=0, next_try_at=None, reason=reason[:2000])

    async with get_session() as session:
        video = await session.get(Video, video_id)
        if video.state != VideoState.ORIGINALITY_PASSED or video.script != script:
            logger.warning("fact_check: %s changed during the check - result dropped", video_id)
            return None
        # The scheduler may have sent the 24-hour message meanwhile.
        data["alerted"] = data["alerted"] or bool((video.fact_check or {}).get("alerted"))
        if outcome == FC.CORRECTED:
            data["alerted"] = False
        video.fact_check = data
        video.claimed_at = None
        to_state = {FC.CORRECTED: VideoState.SCRIPTED, FC.REJECTED: VideoState.REJECTED}.get(outcome, video.state)
        if outcome == FC.CORRECTED:
            video.script, video.shorts_segment = new_script, new_short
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
