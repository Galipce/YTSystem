"""Spec 0013 — idea generation offers only unused trusted concepts; a used, unknown or
mismatched idea is refused before any script; two refusals wait for the next idea slot.

Runs run_idea_gen against aiosqlite with the real Mind Patterns list and sub-niches; Claude,
arq and Telegram are faked."""

import contextlib
import logging
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import shared.db as shared_db
import shared.notify as notify
from services.idea_gen import generator as idea_gen
from shared import concepts as C
from shared import queue as queue_module
from shared.config import settings
from shared.models import Channel, PublishedVideo, StateTransition, Video

NOW = datetime(2026, 12, 15, 14, 10, tzinfo=timezone.utc)
NEXT_SLOT = datetime(2026, 12, 15, 18, 0, tzinfo=timezone.utc)


# Spec 0023: every idea carries a usable thumbnail concept (shared/thumbnail_concept.py).
MP_THUMB = {"focal_subject": "a heavy key in front of an open door", "hook": "Already OPEN",
            "accent_word": "OPEN", "style": "symbolic-object"}


def brief(concept, sub_niche, thumbnail=MP_THUMB, search_term=None):
    # Spec 0024: every idea names its search term - on Mind Patterns the concept's name.
    return {"sub_niche": sub_niche, "concept_anchor": concept, "concept_source": "made up by the model",
            "angle": "a", "title": "t", "hook_direction": "h", "not_a_repeat_reason": "r", "thumbnail": thumbnail,
            "search_term": concept if search_term is None else search_term}


class FakeClaude:
    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, *a, **k):
        return self

    async def generate_json(self, prompt, schema, system, **kwargs):
        self.calls.append({"prompt": prompt, "schema": schema})
        return self.answers.pop(0)


@pytest.fixture
async def env(tmp_path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'ideas.db'}")
    async with engine.begin() as conn:
        for table in (Channel.__table__, Video.__table__, StateTransition.__table__, PublishedVideo.__table__):
            await conn.run_sync(table.create)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    @contextlib.asynccontextmanager
    async def session():
        async with factory() as s:
            yield s

    async with factory() as s:
        ch = Channel(id=uuid.uuid4(), slug="mind_patterns", name="Mind Patterns", niche="psychology", status="active")
        s.add(ch)
        await s.commit()

    scripts, telegrams, enqueued = [], [], []

    async def fake_enqueue_up_to(*a, **k):
        scripts.append(a)

    async def fake_enqueue(function_name, *args, queue_name=None, **kwargs):
        enqueued.append(function_name)

    async def fake_notify(text):
        telegrams.append(text)
        return True

    async def empty(*a, **k):
        return ""

    async def suggests_the_term(term):  # spec 0024: YouTube suggests every term unless a test says otherwise
        return [term]

    for name in ("_recent_trend_context", "_recent_policy_context", "_recent_briefs_context",
                 "_published_titles_context", "_recent_lessons_context", "_recent_competitor_patterns_context"):
        monkeypatch.setattr(idea_gen, name, empty)
    monkeypatch.setattr(idea_gen.search_demand, "fetch_suggestions", suggests_the_term)
    monkeypatch.setattr(idea_gen, "get_session", session)
    monkeypatch.setattr(shared_db, "get_session", session)
    monkeypatch.setattr(idea_gen, "enqueue_up_to", fake_enqueue_up_to)
    monkeypatch.setattr(queue_module, "enqueue", fake_enqueue)
    monkeypatch.setattr(notify, "notify_telegram", fake_notify)
    monkeypatch.setattr(settings, "production_in_flight_limit", 1)
    monkeypatch.setattr(settings, "daily_review_limit", 2)
    monkeypatch.setattr(settings, "waiting_review_limit", 2)

    class Env:
        pass

    e = Env()
    e.factory, e.channel_id, e.scripts, e.telegrams, e.enqueued = factory, ch.id, scripts, telegrams, enqueued
    yield e
    await engine.dispose()


async def _published(env, concept):
    async with env.factory() as s:
        s.add(PublishedVideo(channel_id=env.channel_id, youtube_video_id=uuid.uuid4().hex[:11], title="old",
                             concept=concept, concept_mapped_by="auto"))
        await s.commit()


async def _videos(env):
    async with env.factory() as s:
        from sqlalchemy import select
        return (await s.execute(select(Video))).scalars().all()


async def _run(env, monkeypatch, answers):
    claude = FakeClaude(answers)
    monkeypatch.setattr(idea_gen, "LLMClient", claude)
    result = await idea_gen.run_idea_gen(env.channel_id, now=NOW)
    return result, claude


async def test_offers_only_unused_allowed_concepts(env, monkeypatch):
    await _published(env, "Loss Aversion")
    result, claude = await _run(env, monkeypatch, [brief("the sunk cost effect", "decision_psychology")])
    offered = claude.calls[0]["schema"]["properties"]["concept_anchor"]["enum"]
    concepts = C.load_concepts("mind_patterns")
    assert "Loss Aversion" not in offered and "Sunk Cost Fallacy" in offered
    assert len(offered) == len(concepts) - 1
    assert all(C.find(concepts, name).area in C.AREAS for name in offered)
    assert "- Loss Aversion [" not in claude.calls[0]["prompt"]
    assert "Never pitch a clinical topic" in claude.calls[0]["prompt"]
    [video] = await _videos(env)
    assert str(video.id) == result
    assert video.concept_anchor == "Sunk Cost Fallacy"  # alias stored as the canonical name
    assert "Hal R. Arkes & Catherine Blumer (1985)" in video.brief and "made up by the model" not in video.brief
    assert env.scripts, "the script stage is started after an accepted idea"


async def test_retired_sub_niche_never_offered(env, monkeypatch):
    result, claude = await _run(env, monkeypatch, [brief("Sunk Cost Fallacy", "depression_psychology"),
                                                   brief("Sunk Cost Fallacy", "decision_psychology")])
    offered = claude.calls[0]["schema"]["properties"]["sub_niche"]["enum"]
    assert not {"depression_psychology", "social_anxiety_psychology", "school_failure_psychology"} & set(offered)
    assert "money_psychology" in offered
    assert "retired" in claude.calls[1]["prompt"]  # the first answer was refused for its sub-niche
    [video] = await _videos(env)
    assert video.sub_niche == "decision_psychology"


async def test_sub_niche_must_match_concept_area(env, monkeypatch):
    result, claude = await _run(env, monkeypatch, [brief("Sunk Cost Fallacy", "money_psychology"),
                                                   brief("Mental Accounting", "money_psychology")])
    assert "area" in claude.calls[1]["prompt"]
    [video] = await _videos(env)
    assert (video.concept_anchor, video.sub_niche) == ("Mental Accounting", "money_psychology")


async def test_used_or_unknown_concept_refused_before_script(env, monkeypatch, caplog):
    await _published(env, "Loss Aversion")
    caplog.set_level(logging.WARNING)
    result, claude = await _run(env, monkeypatch, [brief("Loss Aversion", "money_psychology"),
                                                   brief("Quantum Mind Hacking", "money_psychology")])
    assert result is None
    assert await _videos(env) == []
    assert env.scripts == []
    assert len(claude.calls) == 2  # one retry at most
    log = caplog.text
    assert "'Loss Aversion'" in log and "already used" in log
    assert "'Quantum Mind Hacking'" in log and "not on the trusted list" in log


async def test_second_refusal_waits_for_next_slot_without_telegram(env, monkeypatch):
    await _run(env, monkeypatch, [brief("Nope", "money_psychology"), brief("Nope again", "money_psychology")])
    async with env.factory() as s:
        channel = await s.get(Channel, env.channel_id)
        until = channel.idea_refused_until.replace(tzinfo=timezone.utc)
    assert until == NEXT_SLOT
    assert env.telegrams == []
    # No replacement before the slot - not from the sweep, not from a finished video...
    assert await queue_module.trigger_idea_gen_if_room(env.channel_id, now=NOW + timedelta(minutes=10)) == 0
    assert await queue_module.trigger_idea_gen_if_room(env.channel_id, now=NEXT_SLOT - timedelta(seconds=1)) == 0
    assert env.enqueued == []
    # ...and the scheduled trigger at the slot starts it again.
    assert await queue_module.trigger_idea_gen_if_room(env.channel_id, now=NEXT_SLOT) == 1


def test_next_idea_slot():
    at = lambda h, m=0: datetime(2026, 12, 15, h, m, tzinfo=timezone.utc)
    assert queue_module.next_idea_slot(at(0)) == at(6)
    assert queue_module.next_idea_slot(at(5, 59)) == at(6)
    assert queue_module.next_idea_slot(at(18, 1)) == datetime(2026, 12, 16, 0, 0, tzinfo=timezone.utc)


def test_mind_patterns_uses_the_v2_idea_prompt():
    """Review round 1, L-4: the spec 0013 prompt is a new version; v1 is untouched.
    Spec 0023: Mind Patterns moved to v3, Delta Ledger to v4 (thumbnail concept); older versions stay."""
    # Spec 0024: Mind Patterns moved to v4, Delta Ledger to v5 (search term); older versions stay.
    assert idea_gen._prompt_path("mind_patterns").name == "mind_patterns_v4.md"
    assert (idea_gen._prompt_path("mind_patterns").parent / "mind_patterns_v3.md").exists()
    assert (idea_gen._prompt_path("mind_patterns").parent / "mind_patterns_v2.md").exists()
    # Spec 0014 (plan A-1): Delta Ledger's idea prompt is v2 (main actor); its v1 stays in place.
    # Spec 0017 (plan 0017 A-1): Delta Ledger moved to v3 (no recent main actor); v2 stays in place.
    assert idea_gen._prompt_path("delta_ledger").name == "delta_ledger_v5.md"
    assert (idea_gen._prompt_path("delta_ledger").parent / "delta_ledger_v4.md").exists()
    assert (idea_gen._prompt_path("delta_ledger").parent / "delta_ledger_v3.md").exists()
    assert (idea_gen._prompt_path("delta_ledger").parent / "delta_ledger_v2.md").exists()
    assert (idea_gen._prompt_path("delta_ledger").parent / "delta_ledger_v1.md").exists()
    text = idea_gen._prompt_path("mind_patterns").read_text(encoding="utf-8")
    assert "Concepts\n   you may choose from" in text and "Never pitch a clinical topic" in text


# --- Spec 0023, AC-1: the thumbnail concept is born with the idea -------------------------------

async def test_the_idea_carries_its_thumbnail_concept(env, monkeypatch):
    result, claude = await _run(env, monkeypatch, [brief("Sunk Cost Fallacy", "decision_psychology")])
    schema = claude.calls[0]["schema"]
    assert "thumbnail" in schema["required"]
    assert schema["properties"]["thumbnail"]["properties"]["style"]["enum"] == [
        "symbolic-figure", "symbolic-object", "symbolic-scene"]
    [video] = await _videos(env)
    assert video.thumbnail_concept == MP_THUMB


async def test_an_idea_without_a_usable_concept_is_refused_and_the_next_tried(env, monkeypatch, caplog):
    caplog.set_level(logging.WARNING)
    one_shared = dict(MP_THUMB, hook="T OPEN", accent_word="OPEN")  # usable: shares one word with the title "t"
    too_long = dict(MP_THUMB, hook="Door Is Already OPEN")
    result, claude = await _run(env, monkeypatch, [brief("Sunk Cost Fallacy", "decision_psychology", too_long),
                                                   brief("Mental Accounting", "money_psychology", one_shared)])
    assert len(claude.calls) == 2
    assert "thumbnail hook has 4 words" in claude.calls[1]["prompt"]
    assert "thumbnail hook has 4 words" in caplog.text
    [video] = await _videos(env)
    assert video.concept_anchor == "Mental Accounting"
    assert video.thumbnail_concept["hook"] == "T OPEN"


async def test_two_ideas_without_a_concept_wait_for_the_next_slot(env, monkeypatch):
    result, claude = await _run(env, monkeypatch, [brief("Sunk Cost Fallacy", "decision_psychology", None),
                                                   brief("Mental Accounting", "money_psychology", dict(MP_THUMB, style="photo"))])
    assert result is None and await _videos(env) == [] and env.scripts == []
    async with env.factory() as s:
        channel = await s.get(Channel, env.channel_id)
    assert channel.idea_refused_until.replace(tzinfo=timezone.utc) == NEXT_SLOT


def test_v3_prompt_asks_for_the_thumbnail_concept():
    text = idea_gen._prompt_path("mind_patterns").read_text(encoding="utf-8")
    assert "**Thumbnail concept** (`thumbnail`)" in text and "at most 3 words" in text
    v2 = (idea_gen._prompt_path("mind_patterns").parent / "mind_patterns_v2.md").read_text(encoding="utf-8")
    assert "Thumbnail concept" not in v2  # v2 untouched (spec 0013, L-4)


async def test_no_unused_concept_left_holds_without_a_crash(env, monkeypatch):
    # Spec 0024 review round 1 L-3: an empty offer on the first search attempt holds the channel
    # until its next slot (as two refusals do) - no request to Claude, no TypeError.
    async def none_left(session, channel_id, slug):
        return []

    monkeypatch.setattr(idea_gen, "unused_concepts", none_left)
    result, claude = await _run(env, monkeypatch, [])
    assert result is None and claude.calls == [] and await _videos(env) == [] and env.scripts == []
    async with env.factory() as s:
        channel = await s.get(Channel, env.channel_id)
    assert channel.idea_refused_until.replace(tzinfo=timezone.utc) == NEXT_SLOT
