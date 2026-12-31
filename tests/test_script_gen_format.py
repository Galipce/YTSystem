"""Spec 0014 — script_gen checks every new script by code: length, the first 30 seconds, the
Shorts' first sentence; one rewrite for every break together; still breaking → REJECTED and
replaced, no narration; a passing script is marked. Also Delta Ledger's idea records its main
actor. Real SQL on aiosqlite; Claude, arq and the replacement trigger are faked."""

import contextlib
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from services.idea_gen import generator as idea_gen
from services.script_gen import generator as script_gen
from shared import format_rules as F
from shared.models import Channel, PublishedVideo, StateTransition, Video, VideoState


def body(n, start="More"):
    return " ".join([start] + ["word"] * (n - 1))


def mp_script(n=700, opening="Sunk cost fallacy keeps you in a job you hate."):
    """A Mind Patterns script of exactly n words with the given opening."""
    return f"{opening} {body(n - F.word_count(opening))}"


def dl_script(n=1800, opening="Everyone says Nvidia will sell 2 million chips this year."):
    # Spec 0024: a Delta Ledger first sentence states a number (it used to read "Everyone says
    # Nvidia cannot lose this year.", which the number-first rule now sends back).
    return f"{opening} {body(n - F.word_count(opening))}"


def answer(script, shorts="You stayed because you already paid. The full video explains why.", sources=None):
    out = {"unique_angle": "a", "script": script, "shorts_segment": shorts, "cta_line": "Subscribe if this helped."}
    if sources is not None:
        out["sources"] = sources
    return out


# Plan 0017, R-1 (A-2): a Delta Ledger script names at least 3 distinct sources (spec 0017).
DL_SOURCES = [{"publisher": "Nvidia", "document": "FY2026 Q3 10-Q"},
              {"publisher": "TSMC", "document": "Q3 2026 earnings call"},
              {"publisher": "U.S. Census Bureau", "document": "Annual Capital Expenditures Survey 2025"}]


class FakeClaude:
    def __init__(self, answers):
        self.answers = list(answers)
        self.prompts = []

    def __call__(self, *a, **k):
        return self

    async def generate_json(self, prompt, schema, system, **kwargs):
        self.prompts.append(prompt)
        return self.answers.pop(0)


@pytest.fixture
async def env(tmp_path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'scripts.db'}")
    async with engine.begin() as conn:
        for table in (Channel.__table__, Video.__table__, StateTransition.__table__, PublishedVideo.__table__):
            await conn.run_sync(table.create)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    @contextlib.asynccontextmanager
    async def session():
        async with factory() as s:
            yield s

    class Env:
        pass

    e = Env()
    e.factory, e.originality, e.replacements, e.video_id = factory, [], [], None

    async def claim(s, *conditions, **kwargs):
        return e.video_id

    async def fake_enqueue_up_to(*a, **k):
        e.originality.append(a)

    async def fake_trigger(channel_id, now=None):
        e.replacements.append(channel_id)
        return 1

    monkeypatch.setattr(script_gen, "get_session", session)
    monkeypatch.setattr(script_gen, "claim_oldest_video", claim)
    monkeypatch.setattr(script_gen, "enqueue_up_to", fake_enqueue_up_to)
    monkeypatch.setattr(script_gen, "trigger_idea_gen_if_room", fake_trigger)

    async def add(slug, anchor="Sunk Cost Fallacy", main_actor=None, state=VideoState.IDEA):
        async with factory() as s:
            ch = (await s.execute(select(Channel).where(Channel.slug == slug))).scalar_one_or_none()
            if ch is None:
                ch = Channel(id=uuid.uuid4(), slug=slug, name=slug, niche="n", status="active")
                s.add(ch)
            v = Video(id=uuid.uuid4(), channel=slug, channel_id=ch.id, niche="n", state=state, title="t",
                      concept_anchor=anchor, main_actor=main_actor, brief="Angle: a")
            s.add(v)
            await s.commit()
            e.video_id = v.id
            return v.id

    e.add = add

    async def run(answers):
        claude = FakeClaude(answers)
        monkeypatch.setattr(script_gen, "LLMClient", claude)
        result = await script_gen.run_script_gen()
        async with factory() as s:
            video = await s.get(Video, e.video_id)
            reasons = (await s.execute(select(StateTransition.reason).where(StateTransition.video_id == e.video_id))).scalars().all()
        return result, claude, video, reasons

    e.run = run
    yield e
    await engine.dispose()


# --- AC-1 / AC-2: length ---------------------------------------------------------------------


@pytest.mark.parametrize("n, rewrites", [(660, 0), (940, 0), (659, 1), (941, 1)])
async def test_mind_patterns_length_bounds(env, n, rewrites):
    await env.add("mind_patterns")
    result, claude, video, _ = await env.run([answer(mp_script(n)), answer(mp_script(700))])
    assert len(claude.prompts) == 1 + rewrites
    assert "660-940 words" in claude.prompts[0]
    if rewrites:
        assert f"length: {n} words, the channel's range is 660-940" in claude.prompts[1]
    assert video.state == VideoState.SCRIPTED and video.format_rules == F.MARK


@pytest.mark.parametrize("n, ok", [(1599, False), (1600, True), (2300, True), (2301, False)])
async def test_delta_ledger_length_bounds(env, n, ok):
    await env.add("delta_ledger", anchor="Nvidia's data-center claim", main_actor="Nvidia")
    _, claude, video, _ = await env.run([answer(dl_script(n), sources=DL_SOURCES),
                                         answer(dl_script(n), sources=DL_SOURCES)])
    assert "1600-2300 words" in claude.prompts[0] and "Main actor to name in the first 75 words: Nvidia" in claude.prompts[0]
    assert video.state == (VideoState.SCRIPTED if ok else VideoState.REJECTED)
    assert len(claude.prompts) == (1 if ok else 2)


async def test_still_outside_after_rewrite_rejected_without_narration(env):
    await env.add("mind_patterns")
    result, claude, video, reasons = await env.run([answer(mp_script(500)), answer(mp_script(1200))])
    assert result is None
    assert len(claude.prompts) == 2  # one rewrite, no third request
    assert video.state == VideoState.REJECTED and video.script is None and video.format_rules is None
    assert env.originality == []  # nothing goes on toward narration
    assert env.replacements == [video.channel_id]  # replaced at once (spec 0011)
    [reason] = reasons
    assert "length: 1200 words, the channel's range is 660-940" in reason and "replaced" in reason


# --- AC-6 / AC-7: the opening and every break in one rewrite ---------------------------------


async def test_delta_idea_without_main_actor_breaks(env):
    await env.add("delta_ledger", anchor="the chip boom", main_actor=None)
    _, claude, video, reasons = await env.run([answer(dl_script()), answer(dl_script())])
    assert "Main actor" not in claude.prompts[0]
    assert video.state == VideoState.REJECTED
    assert "no main actor" in reasons[0]


async def test_mind_patterns_alias_in_opening_passes(env):
    # VERIFY F-1: the pipeline hands the concept's aliases to the opening rule, not only its name.
    await env.add("mind_patterns", anchor="Sunk Cost Fallacy")
    _, claude, video, _ = await env.run([answer(mp_script(opening="The sunk cost effect keeps you in a job you hate."))])
    assert len(claude.prompts) == 1
    assert video.state == VideoState.SCRIPTED and video.format_rules == F.MARK


async def test_every_break_in_one_rewrite(env):
    await env.add("mind_patterns")
    bad = answer(mp_script(600, opening="Welcome back, today we're going to talk about why you stay."),
                 shorts="Did you know that most people never quit a job they already hate? Wild.")
    _, claude, video, _ = await env.run([bad, answer(mp_script())])
    assert len(claude.prompts) == 2
    rewrite = claude.prompts[1]
    for rule in ("length: 600 words", '"welcome"', '"today we\'re going to"', "not named in the first 75 words",
                 "shorts: the first sentence has", 'opens with "did you know"'):
        assert rule in rewrite, rule
    assert video.state == VideoState.SCRIPTED


async def test_history_names_every_rule(env):
    await env.add("mind_patterns")
    bad = answer(mp_script(600, opening="In this video we look at why you stay in a job you hate."),
                 shorts="Here's why you stay in a job you hate, explained. Watch.")
    _, claude, video, [reason] = await env.run([bad, bad])
    assert len(claude.prompts) == 2
    assert video.state == VideoState.REJECTED
    for rule in ("length: 600 words", '"in this video"', "not named", "shorts: the first sentence has", '"here\'s why"'):
        assert rule in reason, rule


# --- AC-10: the mark --------------------------------------------------------------------------


async def test_passing_script_is_marked(env):
    await env.add("mind_patterns")
    result, claude, video, [reason] = await env.run([answer(mp_script())])
    assert result == str(video.id) and len(claude.prompts) == 1
    assert video.format_rules == F.MARK and video.state == VideoState.SCRIPTED
    assert "word_count=700" in reason
    assert env.originality and env.replacements == []


def test_both_channels_use_the_v2_script_prompt():
    # Plan 0017, A-1: Delta Ledger moved to v3 (its sources, spec 0017); its v1 and v2 stay in place.
    # Plan 0019, A-4: both moved one version on (the episode structure comes with the request).
    # Spec 0024: both moved one version on again (the number-first / concept-within-40 opening).
    for slug, version in (("mind_patterns", 4), ("delta_ledger", 5)):
        path = script_gen._prompt_path(slug)
        assert path.name == f"{slug}_v{version}.md"
        assert all((path.parent / f"{slug}_v{v}.md").exists() for v in range(1, version))
        text = path.read_text(encoding="utf-8")
        assert "first 75 words" in text and "at most 8 words" in text


# --- Delta Ledger's idea names its main actor (requirement 4) ---------------------------------


def test_delta_brief_schema_requires_main_actor():
    schema = idea_gen._brief_schema("delta_ledger")
    assert "main_actor" in schema["required"] and schema["properties"]["main_actor"]["maxLength"] == 120
    mp = idea_gen._brief_schema("mind_patterns", ["Sunk Cost Fallacy"], ["decision_psychology"])
    assert "main_actor" not in mp["properties"]


# --- Spec 0024 (AC-6, AC-7, AC-8): the opening goes back for a rewrite -----------------------


async def test_a_delta_ledger_script_without_a_number_first_is_rewritten(env):
    await env.add("delta_ledger", anchor="Nvidia's data-center claim", main_actor="Nvidia")
    no_number = answer(dl_script(opening="Everyone says Nvidia cannot lose this year."), sources=DL_SOURCES)
    _, claude, video, _ = await env.run([no_number, answer(dl_script(), sources=DL_SOURCES)])
    assert "The first sentence contains a number" in claude.prompts[0]
    assert "the first sentence states no number" in claude.prompts[1]
    assert video.state == VideoState.SCRIPTED


async def test_a_mind_patterns_concept_after_word_40_is_rewritten(env):
    await env.add("mind_patterns", anchor="Sunk Cost Fallacy")
    late = " ".join(["You paid for the gym all year."] + ["word"] * 40) + " Sunk Cost Fallacy explains it."
    _, claude, video, _ = await env.run([answer(mp_script(opening=late)), answer(mp_script())])
    assert "named within the first 40 words" in claude.prompts[0]
    assert 'the concept ("Sunk Cost Fallacy") is not named within the first 40 words' in claude.prompts[1]
    assert video.state == VideoState.SCRIPTED


@pytest.mark.parametrize("slug, opening", [
    ("mind_patterns", "In 2019, a study of gym members found Sunk Cost Fallacy everywhere."),
    ("delta_ledger", "Back in 2021, Nvidia promised 3 new fabs."),
    ("mind_patterns", "For decades, Sunk Cost Fallacy puzzled economists."),
    ("delta_ledger", "To understand Nvidia's 4 bets, start with the cloud."),
    ("mind_patterns", "Let's start with Sunk Cost Fallacy and a gym card."),
])
async def test_a_background_opening_is_rewritten_on_both_channels(env, slug, opening):
    if slug == "delta_ledger":
        await env.add(slug, anchor="Nvidia's data-center claim", main_actor="Nvidia")
        first, second = answer(dl_script(opening=opening), sources=DL_SOURCES), answer(dl_script(), sources=DL_SOURCES)
    else:
        await env.add(slug)
        first, second = answer(mp_script(opening=opening)), answer(mp_script())
    _, claude, video, _ = await env.run([first, second])
    assert len(claude.prompts) == 2 and "opens with background" in claude.prompts[1]
    assert video.state == VideoState.SCRIPTED
