"""Spec 0017, AC-1 — a Delta Ledger idea whose main actor repeats one of the last 8 long-form
videos is refused before any script; one retry in the same trigger; a second refusal waits for
the next scheduled idea slot, logged, no Telegram.

Runs run_idea_gen against aiosqlite with Delta Ledger's real actor rules; Claude, arq and
Telegram are faked (the harness of tests/test_idea_gen_concepts.py)."""

import logging
import uuid
from datetime import timedelta, timezone

from sqlalchemy import select

from services.idea_gen import generator as idea_gen
from shared import queue as queue_module
from shared.models import Channel, PublishedVideo, Video, VideoState
from tests.test_idea_gen_concepts import NEXT_SLOT, NOW, FakeClaude, env  # noqa: F401 - the fixture

assert env


# Spec 0023: every idea carries a usable thumbnail concept (shared/thumbnail_concept.py).
DL_THUMB = {"focal_subject": "a cracked smartphone chip", "hook": "Half GONE",
            "accent_word": "GONE", "style": "editorial-subject"}


def dl_brief(actor, title="Why It Matters", thumbnail=DL_THUMB, search_term=None):
    # Spec 0024: every idea names its search term - here the actor's name.
    return {"sub_niche": "kanitlar_ai_economy", "concept_anchor": f"{actor} claim vs reality",
            "concept_source": f"{actor} 10-K", "angle": "a", "title": title, "hook_direction": "h",
            "not_a_repeat_reason": "r", "main_actor": actor, "thumbnail": thumbnail,
            "search_term": (actor or "x") if search_term is None else search_term}


async def _delta_ledger(env):
    async with env.factory() as s:
        ch = await s.get(Channel, env.channel_id)
        ch.slug, ch.name, ch.niche = "delta_ledger", "Delta Ledger", "ai"
        await s.commit()


async def _published(env, actor, days_ago, kind="long"):
    async with env.factory() as s:
        s.add(PublishedVideo(channel_id=env.channel_id, youtube_video_id=uuid.uuid4().hex[:11], title=f"About {actor}",
                             published_at=NOW - timedelta(days=days_ago), kind=kind, main_actor=actor,
                             main_actor_mapped_by="auto"))
        await s.commit()


async def _videos(env):
    async with env.factory() as s:
        return (await s.execute(select(Video))).scalars().all()


async def _run(env, monkeypatch, answers):
    claude = FakeClaude(answers)
    monkeypatch.setattr(idea_gen, "LLMClient", claude)
    return await idea_gen.run_idea_gen(env.channel_id, now=NOW), claude


async def test_recent_actor_refused_before_script(env, monkeypatch, caplog):
    await _delta_ledger(env)
    await _published(env, "Nvidia", days_ago=3)
    caplog.set_level(logging.WARNING)
    result, claude = await _run(env, monkeypatch, [dl_brief("NVIDIA Corp."), dl_brief("Intel")])
    assert "## Recent main actors" in claude.calls[0]["prompt"] and "- Nvidia" in claude.calls[0]["prompt"]
    assert claude.calls[0]["schema"]["properties"]["main_actor"]
    assert len(claude.calls) == 2  # retried once, in the same trigger
    assert "same as one of the last 8" in claude.calls[1]["prompt"]
    assert "'NVIDIA Corp.'" in caplog.text and "(Nvidia)" in caplog.text
    [video] = await _videos(env)
    assert str(video.id) == result and video.main_actor == "Intel"
    assert env.scripts, "the accepted idea goes on to the script"


async def test_second_refusal_waits_without_telegram(env, monkeypatch, caplog):
    await _delta_ledger(env)
    await _published(env, "Nvidia", days_ago=3)
    caplog.set_level(logging.WARNING)
    result, claude = await _run(env, monkeypatch, [dl_brief("Nvidia"), dl_brief("")])
    assert result is None
    assert len(claude.calls) == 2  # no third request
    assert await _videos(env) == [] and env.scripts == []  # no script request
    assert "no main actor named" in caplog.text and "two ideas refused" in caplog.text
    async with env.factory() as s:
        until = (await s.get(Channel, env.channel_id)).idea_refused_until.replace(tzinfo=timezone.utc)
    assert until == NEXT_SLOT
    assert env.telegrams == []
    assert await queue_module.trigger_idea_gen_if_room(env.channel_id, now=NOW + timedelta(minutes=10)) == 0
    assert await queue_module.trigger_idea_gen_if_room(env.channel_id, now=NEXT_SLOT) == 1


async def test_ninth_newest_and_rejected_actor_accepted(env, monkeypatch):
    """AC-2 through the generator: the 9th newest and a rejected video's actor are free."""
    await _delta_ledger(env)
    await _published(env, "Nvidia", days_ago=30)
    for i in range(8):
        await _published(env, f"Actor{i}", days_ago=i + 1)
    async with env.factory() as s:
        s.add(Video(id=uuid.uuid4(), channel="Delta Ledger", channel_id=env.channel_id, niche="ai",
                    state=VideoState.REJECTED, main_actor="Intel", title="rejected"))
        await s.commit()
    result, claude = await _run(env, monkeypatch, [dl_brief("Nvidia")])
    assert result is not None and len(claude.calls) == 1
    async with env.factory() as s:  # out of production (spec 0011 holds the channel otherwise)
        (await s.get(Video, uuid.UUID(result))).state = VideoState.REJECTED
        await s.commit()
    result, claude = await _run(env, monkeypatch, [dl_brief("Intel")])
    assert result is not None and len(claude.calls) == 1


async def test_owner_group_counts_as_the_same_actor(env, monkeypatch):
    await _delta_ledger(env)
    await _published(env, "Google", days_ago=2)
    result, claude = await _run(env, monkeypatch, [dl_brief("Alphabet Inc."), dl_brief("Microsoft")])
    assert len(claude.calls) == 2
    [video] = await _videos(env)
    assert video.main_actor == "Microsoft"


async def test_v3_prompt_drops_the_quietly_shape():
    # Spec 0023: v4 is v3 plus the thumbnail concept; v3 stays in place. Spec 0024: v5 replaces
    # the "actor in the first 4 words" title rule with "starts with the search term" - the spec
    # 0017 wording is checked in v4, which stays in place unchanged.
    assert idea_gen._prompt_path("delta_ledger").name == "delta_ledger_v5.md"
    text = (idea_gen._prompt_path("delta_ledger").parent / "delta_ledger_v4.md").read_text(encoding="utf-8")
    assert (idea_gen._prompt_path("delta_ledger").parent / "delta_ledger_v3.md").exists()
    assert "Quietly Rehiring" not in idea_gen._prompt_path("delta_ledger").read_text(encoding="utf-8")
    assert "Quietly Rehiring" not in text and "within its first 4 words" in text
    assert "Recent main actors" in text
    v2 = (idea_gen._prompt_path("delta_ledger").parent / "delta_ledger_v2.md").read_text(encoding="utf-8")
    assert "Quietly Rehiring" in v2  # v2 untouched (spec 0013, L-4)
    assert "'quietly' framing" not in (idea_gen._sources_path("delta_ledger")).read_text(encoding="utf-8")


async def test_a_delta_ledger_idea_without_a_usable_concept_is_refused(env, monkeypatch, caplog):
    # Spec 0023, AC-1: the thumbnail refusal joins the actor refusal loop.
    await _delta_ledger(env)
    caplog.set_level(logging.WARNING)
    repeats = dict(DL_THUMB, hook="Microsoft MATTERS", accent_word="MATTERS")  # title "Why It Matters" + 0
    bad = dict(DL_THUMB, hook="Why It MATTERS", accent_word="MATTERS")  # shares "why", "it", "matters"
    result, claude = await _run(env, monkeypatch, [dl_brief("Nvidia", thumbnail=bad), dl_brief("Microsoft", thumbnail=repeats)])
    assert "repeats the title" in claude.calls[1]["prompt"]
    assert claude.calls[0]["schema"]["properties"]["thumbnail"]["properties"]["style"]["enum"] == [
        "editorial-subject", "big-number", "rise-fall-chart", "claim-vs-reality"]
    [video] = await _videos(env)
    assert video.main_actor == "Microsoft" and video.thumbnail_concept["hook"] == "Microsoft MATTERS"
