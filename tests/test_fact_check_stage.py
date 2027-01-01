"""Spec 0030 - the fact check stage: check, one correction, re-check; nothing is recorded before it
is finished. Real SQL on aiosqlite; Claude, arq and Telegram are faked."""

import contextlib
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from services.script_gen import facts
from shared import fact_check as FC
from shared.llm_client import SEARCHED, ClaudeCodeInvalidAnswer, ClaudeCodeTemporary
from shared.models import Channel, PublishedVideo, StateTransition, Video, VideoState

URL = "https://investor.example/q3"
OLD = "Meta guides 2026 spending at 115 billion dollars."
NEW = "Meta guides 2026 spending at 135 billion dollars."
BODY = " ".join(["word"] * 1200)
SCRIPT = f"Meta spends 40 billion dollars a year. {OLD} {BODY}."
SHORT = f"{OLD} The full video explains why."


def claim(verdict, quote=OLD, correct=""):
    return {"quote": quote, "claim": "c", "verdict": verdict, "correct": correct, "publisher": "Meta",
            "url": "" if verdict == "not_found" else URL, "date": "2026-10-21", "affected": []}


def checked(*claims):
    return {"claims": list(claims), SEARCHED: [{"url": URL, "title": "Q3"}]}


WRONG = claim("outdated", correct="135 billion dollars")
FIXED = {"correctable": True, "reason": "", "replacements": [{"old": OLD, "new": NEW}]}


class FakeClaude:
    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def __call__(self):
        return self

    async def generate_json(self, prompt, schema, **kwargs):
        self.calls.append((prompt, kwargs))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
async def env(tmp_path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'facts.db'}")
    async with engine.begin() as conn:
        for table in (Channel.__table__, Video.__table__, StateTransition.__table__, PublishedVideo.__table__):
            await conn.run_sync(table.create)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    @contextlib.asynccontextmanager
    async def session():
        async with factory() as s:
            yield s

    class Env:
        jobs, replaced, video_id = [], [], None

    e = Env()
    e.jobs, e.replaced, e.session = [], [], session

    async def claim_one(s, *conditions, **kwargs):
        return (await s.execute(select(Video.id).where(*conditions))).scalars().first()

    async def enqueue_up_to(name, queue, cap, *conditions):
        async with factory() as s:
            e.jobs += [name] * min(cap, len((await s.execute(select(Video.id).where(*conditions))).all()))

    async def replace(channel_id, now=None):
        e.replaced.append(channel_id)

    monkeypatch.setattr(facts, "get_session", session)
    monkeypatch.setattr(facts, "claim_oldest_video", claim_one)
    monkeypatch.setattr(facts, "enqueue_up_to", enqueue_up_to)
    monkeypatch.setattr(facts, "trigger_idea_gen_if_room", replace)
    monkeypatch.setattr(facts.F, "load_format", lambda slug: None)

    async def add(**extra):
        async with factory() as s:
            ch = Channel(id=uuid.uuid4(), slug="delta_ledger", name="d", niche="n", status="active")
            v = Video(id=uuid.uuid4(), channel="d", channel_id=ch.id, niche="n", concept_anchor="a",
                      **{"title": "t", "state": VideoState.ORIGINALITY_PASSED, "script": SCRIPT, "shorts_segment": SHORT, **extra})
            s.add_all([ch, v])
            await s.commit()
            e.video_id = v.id

    async def get():
        async with factory() as s:
            return await s.get(Video, e.video_id)

    async def change(**values):
        async with factory() as s:
            v = await s.get(Video, e.video_id)
            for k, value in values.items():
                setattr(v, k, value)
            await s.commit()

    async def run(*answers):
        claude = FakeClaude(answers)
        monkeypatch.setattr(facts, "LLMClient", claude)
        await facts.run_fact_check()
        return claude

    async def reasons():
        async with factory() as s:
            return (await s.execute(select(StateTransition.reason))).scalars().all()

    async def matches(condition):
        async with factory() as s:
            return bool((await s.execute(select(Video.id).where(condition))).all())

    e.add, e.get, e.change, e.run, e.reasons, e.matches = add, get, change, run, reasons, matches
    yield e
    await engine.dispose()


async def test_a_contradicted_figure_is_corrected_once_and_goes_on(env):
    await env.add()
    claude = await env.run(checked(WRONG), FIXED)
    video = await env.get()
    assert URL not in SCRIPT and "135 billion dollars" in claude.calls[1][0]
    assert video.state == VideoState.SCRIPTED and video.originality_score is None
    assert OLD not in video.script and NEW in video.script and video.shorts_segment.startswith(NEW)
    assert env.jobs == ["check_originality"]
    assert URL in (await env.reasons())[0]

    await env.change(state=VideoState.ORIGINALITY_PASSED)  # the originality gate passed it again
    again = await env.run(checked(claim("supported", NEW)))
    assert "Check only these sentences" in again.calls[0][0] and NEW in again.calls[0][0]
    video = await env.get()
    assert video.fact_check["status"] == FC.PASSED and env.jobs[-1] == "generate_assets"
    assert FC.card(video)["corrections"][0]["old"] == OLD


async def test_still_wrong_after_the_correction_is_rejected_and_replaced(env):
    await env.add()
    await env.run(checked(WRONG), FIXED)
    await env.change(state=VideoState.ORIGINALITY_PASSED)
    await env.run(checked(claim("contradicted", NEW, "145 billion dollars")))
    video = await env.get()
    assert video.state == VideoState.REJECTED and env.replaced == [video.channel_id]
    last = (await env.reasons())[-1]
    assert NEW[:40] in last and URL in last


async def test_a_correction_that_cannot_be_made_is_rejected(env):
    await env.add()
    await env.run(checked(WRONG), {"correctable": False, "reason": "the thesis falls", "replacements": []})
    assert (await env.get()).state == VideoState.REJECTED and env.replaced


async def test_not_found_goes_on(env):
    await env.add()
    await env.run(checked(claim("not_found")))
    video = await env.get()
    assert video.state == VideoState.ORIGINALITY_PASSED and video.fact_check["status"] == FC.PASSED
    assert [c["quote"] for c in FC.card(video)["not_found"]] == [OLD] and env.jobs == ["generate_assets"]


async def test_no_narration_without_a_finished_check(env):
    await env.add()
    assert not await env.matches(FC.narration_ready()) and await env.matches(FC.check_due())
    for status, ready in ((FC.WAITING, False), (FC.CORRECTED, False), (FC.PASSED, True)):
        await env.change(fact_check={**FC.start(datetime.now(timezone.utc)), "status": status})
        assert await env.matches(FC.narration_ready()) is ready
        assert await env.matches(FC.check_due()) is not ready
    # A coherence repair of a video that already has its narration does not wait (plan R-10).
    await env.change(fact_check=None, assets_manifest={"scenes": []})
    assert await env.matches(FC.narration_ready()) and not await env.matches(FC.check_due())

    import inspect

    from services.asset_gen import generator as asset_gen
    assert "claim_oldest_video(session, fact_check.narration_ready()" in inspect.getsource(asset_gen.run_asset_gen)


@pytest.mark.parametrize("failure", [RuntimeError("allowance used up"), {"claims": [], SEARCHED: []}])
async def test_a_failed_run_waits_and_is_tried_again(env, failure):
    await env.add()
    await env.run(failure)
    video = await env.get()
    assert video.state == VideoState.ORIGINALITY_PASSED and video.script == SCRIPT and env.jobs == []
    assert video.fact_check["status"] == FC.WAITING and video.claimed_at is None
    now = datetime.now(timezone.utc)
    assert not await env.matches(FC.check_due(now)) and not await env.matches(FC.narration_ready())
    assert FC.pending(video)
    assert await env.matches(FC.check_due(now + timedelta(minutes=31)))


async def test_never_more_than_three_requests(env):
    await env.add()
    first = await env.run(checked(WRONG), RuntimeError("time-out"))
    assert (await env.get()).fact_check["requests"] == 1
    await env.change(fact_check={**(await env.get()).fact_check, "next_try_at": None})
    second = await env.run(FIXED)  # the check is not asked again
    assert "## Findings" in second.calls[0][0]
    await env.change(state=VideoState.ORIGINALITY_PASSED)
    third = await env.run(checked(claim("supported", NEW)))
    assert (await env.get()).fact_check["requests"] == FC.MAX_REQUESTS == 3
    assert all(kwargs["attempts"] == 1 for c in (first, second, third) for _, kwargs in c.calls)


async def test_unusable_answers_end_in_a_rejection(env):
    # Review round 1, M-2: they are answered requests, so they count and do not go on for ever.
    await env.add()
    nothing = {"claims": [], SEARCHED: []}
    for _ in range(FC.MAX_REQUESTS):
        await env.run(nothing)
        assert (await env.get()).state == VideoState.ORIGINALITY_PASSED
        await env.change(fact_check={**(await env.get()).fact_check, "next_try_at": None})
    last = await env.run()
    video = await env.get()
    assert last.calls == [] and video.state == VideoState.REJECTED and env.replaced == [video.channel_id]


async def test_an_answer_without_the_asked_shape_counts(env):
    # Review round 2, L-8: answered, so it counts; a time-out does not.
    await env.add()
    await env.run(ClaudeCodeInvalidAnswer("no structured output"))
    assert (await env.get()).fact_check["requests"] == 1
    await env.change(fact_check={**(await env.get()).fact_check, "next_try_at": None})
    await env.run(ClaudeCodeTemporary("time-out"))
    assert (await env.get()).fact_check["requests"] == 1


async def test_a_wrong_sentence_taken_out_needs_no_recheck(env):
    await env.add(script=f"Meta spends 40 billion dollars a year. {OLD} More {BODY}.",
                  shorts_segment="Why does it spend so much? The full video explains why.")
    await env.run(checked(WRONG), {"correctable": True, "reason": "", "replacements": [{"old": OLD, "new": ""}]})
    assert OLD not in (await env.get()).script
    await env.change(state=VideoState.ORIGINALITY_PASSED)
    claude = await env.run()
    video = await env.get()
    assert claude.calls == [] and video.fact_check["status"] == FC.PASSED and env.jobs[-1] == "generate_assets"


async def test_the_recheck_gets_the_finding_and_lists_what_it_skips(env):
    await env.add(shorts_segment="The guide was 115 billion dollars. The full video explains why.")
    await env.run(checked(WRONG), FIXED)
    await env.change(state=VideoState.ORIGINALITY_PASSED)
    claude = await env.run(checked(claim("supported", NEW)))
    assert "What the first check found wrong" in claude.calls[0][0] and "The guide was 115" in claude.calls[0][0]
    [skipped] = FC.card(await env.get())["not_found"]
    assert skipped["quote"] == "The guide was 115 billion dollars." and skipped["note"]


async def test_a_known_wrong_figure_the_recheck_skips_stops_the_video(env):
    left = "The guide was 115 billion dollars."
    await env.add(shorts_segment=f"{left} The full video explains why.")
    await env.run(checked({**WRONG, "affected": [left]}), FIXED)
    await env.change(state=VideoState.ORIGINALITY_PASSED)
    await env.run(checked(claim("supported", NEW)))
    assert (await env.get()).state == VideoState.REJECTED and left in (await env.reasons())[-1]


async def test_no_correction_without_a_request_left_to_check_it(env):
    await env.add()
    await env.run({"claims": [], SEARCHED: []})
    await env.change(fact_check={**(await env.get()).fact_check, "next_try_at": None})
    claude = await env.run(checked(WRONG))
    assert len(claude.calls) == 1 and (await env.get()).state == VideoState.REJECTED


async def test_the_recheck_never_drops_a_contradiction_elsewhere(env):
    # Review round 1, H-4.
    await env.add()
    await env.run(checked(WRONG), FIXED)
    await env.change(state=VideoState.ORIGINALITY_PASSED)
    other = "Meta spends 40 billion dollars a year."
    await env.run(checked(claim("supported", NEW), claim("contradicted", other, "37 billion dollars")))
    assert (await env.get()).state == VideoState.REJECTED and other in (await env.reasons())[-1]


async def test_the_title_and_the_closing_line_are_checked_and_corrected(env):
    await env.add(title="Meta Capex Is 115 Billion Dollars", cta_line=OLD)
    wrong = {**WRONG, "affected": ["Meta Capex Is 115 Billion Dollars"]}
    fixed = {**FIXED, "replacements": FIXED["replacements"] + [
        {"old": "Meta Capex Is 115 Billion Dollars", "new": "Meta Capex Is 135 Billion Dollars"}]}
    claude = await env.run(checked(wrong), fixed)
    assert "Meta Capex Is 115" in claude.calls[0][0] and "Closing line" in claude.calls[0][0]
    video = await env.get()
    assert video.title == "Meta Capex Is 135 Billion Dollars" and video.cta_line == NEW


async def test_a_corrected_script_passes_format_and_originality_again(env, monkeypatch):
    seen = []

    def breaks(result, *a, **k):
        seen.append(result["script"])
        return ["length: too short"]

    monkeypatch.setattr(facts.F, "load_format", lambda slug: object())
    monkeypatch.setattr(facts, "format_breaks", breaks)
    await env.add()
    await env.run(checked(WRONG), FIXED)
    assert NEW in seen[0]
    assert (await env.get()).state == VideoState.REJECTED and "length: too short" in (await env.reasons())[-1]
    # The pass through originality: test_a_contradicted_figure_is_corrected_once_and_goes_on.


async def test_a_video_changed_meanwhile_keeps_its_change(env, monkeypatch):
    await env.add()

    class Slow(FakeClaude):
        async def generate_json(self, prompt, schema, **kwargs):
            await env.change(state=VideoState.REJECTED)
            return await super().generate_json(prompt, schema, **kwargs)

    monkeypatch.setattr(facts, "LLMClient", Slow([checked(claim("supported"))]))
    await facts.run_fact_check()
    video = await env.get()
    assert video.state == VideoState.REJECTED and video.fact_check is None


async def test_one_message_after_24_hours(env, monkeypatch):
    from scheduler import main as scheduler

    sent = []

    up = [False]

    async def notify(text):
        if up[0]:
            sent.append(text)
        return up[0]

    monkeypatch.setattr(scheduler, "notify_telegram", notify)
    now = datetime.now(timezone.utc)
    await env.add(fact_check=FC.start(now - timedelta(hours=23, minutes=50)))

    async def tick(at):
        async with env.session() as s:
            await scheduler._alert_unchecked_facts(s, at)

    await tick(now)
    assert sent == []
    await tick(now + timedelta(minutes=11))  # Telegram does not answer: sent by the next sweep
    up[0] = True
    await tick(now + timedelta(minutes=21))
    await tick(now + timedelta(hours=5))
    assert len(sent) == 1 and "could not be checked for 24 hours" in sent[0]
    await env.run(RuntimeError("still down"))  # a later failed run keeps the mark
    await tick(now + timedelta(hours=9))
    assert len(sent) == 1
    await env.change(fact_check={**(await env.get()).fact_check, "next_try_at": None})
    await env.run(checked(WRONG), FIXED)  # and so does a correction
    await env.change(state=VideoState.ORIGINALITY_PASSED)
    await tick(now + timedelta(days=3))
    assert len(sent) == 1
