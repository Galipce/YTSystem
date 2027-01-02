"""Spec 0035 - the owner's planned ideas are made first, in order, each once; the channel's own rules
still hold, and without a usable planned idea the channel chooses freely as before."""

import uuid

import pytest
from sqlalchemy import select

from services.idea_gen import generator as idea_gen
from shared import concepts as C
from shared import planned_ideas as P
from shared.actors import load_actor_rules, same_actor
from shared.models import StateTransition, Video, VideoState
from tests.conftest import REAL_LOAD_PLANNED
from tests.test_idea_gen_actors import _delta_ledger, dl_brief
from tests.test_idea_gen_actors import _published as _published_actor
from tests.test_idea_gen_concepts import _published, _run, _videos, brief, env  # noqa: F401 - the fixture

assert env
SLUGS = ("delta_ledger", "mind_patterns")


def _idea(id, **change):
    return P.PlannedIdea(**{"id": id, "search_term": "halo effect", "sub_niche": "decision_psychology", "title": f"T {id}",
                            "angle": f"angle of {id}", "hook": "h", "evidence": "seen by the owner only", **change})


MP = [_idea("halo", concept="Halo Effect"),
      _idea("illusion", concept="Money Illusion", search_term="money illusion", sub_niche="money_psychology")]
DL = [_idea("foxconn", main_actor="Foxconn", search_term="foxconn wisconsin", sub_niche="capex_dosyalari"),
      _idea("nokia", main_actor="Nokia", search_term="nokia downfall", sub_niche="emsal_tarihsel")]


@pytest.fixture
def plan(monkeypatch):
    return lambda ideas: monkeypatch.setattr(P, "load_planned", lambda *a, **k: ideas)


async def _free(env, video_id, state=VideoState.REJECTED):
    async with env.factory() as s:  # out of production, so that the channel may make the next one
        (await s.get(Video, uuid.UUID(video_id))).state = state
        await s.commit()


async def _reasons(env):
    async with env.factory() as s:
        return (await s.execute(select(StateTransition.reason))).scalars().all()


async def test_the_first_planned_idea_is_made_whatever_claude_prefers(env, monkeypatch, plan):
    plan(MP)
    result, claude = await _run(env, monkeypatch, [brief("Sunk Cost Fallacy", "money_psychology")])
    [call] = claude.calls
    assert "## Planned idea" in call["prompt"] and "angle of halo" in call["prompt"] and "illusion" not in call["prompt"]
    assert "seen by the owner only" not in call["prompt"]
    assert call["schema"]["properties"]["concept_anchor"]["enum"] == ["Halo Effect"]
    [video] = await _videos(env)
    assert (video.concept_anchor, video.sub_niche, video.search_term) == ("Halo Effect", "decision_psychology", "halo effect")
    assert await _reasons(env) == ["idea_gen: planned halo"] and env.scripts


async def test_each_planned_idea_is_tried_once_then_the_channel_chooses(env, monkeypatch, plan):
    plan(MP)
    for _ in MP:
        result, _c = await _run(env, monkeypatch, [brief("Halo Effect", "decision_psychology")])
        await _free(env, result)
    result, claude = await _run(env, monkeypatch, [brief("Halo Effect", "decision_psychology")])
    assert "## Planned idea" not in claude.calls[0]["prompt"]
    assert await _reasons(env) == ["idea_gen: planned halo", "idea_gen: planned illusion", "idea_gen"]


async def test_a_used_concept_loses_its_turn(env, monkeypatch, plan):
    plan(MP)
    await _published(env, "Halo Effect")
    await _run(env, monkeypatch, [brief("x", "x")])
    assert [v.concept_anchor for v in await _videos(env)] == ["Money Illusion"]


async def test_a_recent_actor_waits_and_comes_back(env, monkeypatch, plan):
    plan(DL)
    await _delta_ledger(env)
    await _published_actor(env, "Foxconn", days_ago=3)
    result, claude = await _run(env, monkeypatch, [dl_brief("Nvidia")])
    [video] = await _videos(env)
    assert (video.main_actor, video.search_term, video.sub_niche) == ("Nokia", "nokia downfall", "emsal_tarihsel")
    for i in range(8):
        await _published_actor(env, f"Actor{i}", days_ago=1)
    await _free(env, result)
    await _run(env, monkeypatch, [dl_brief("Nvidia")])
    assert {v.main_actor for v in await _videos(env)} == {"Nokia", "Foxconn"}


async def test_no_search_demand_keeps_the_owners_choice(env, monkeypatch, plan):
    plan(MP)

    async def nothing(term):
        return []

    monkeypatch.setattr(idea_gen.search_demand, "fetch_suggestions", nothing)
    _, claude = await _run(env, monkeypatch, [brief("Halo Effect", "decision_psychology")])
    [video] = await _videos(env)
    assert len(claude.calls) == 1 and (video.concept_anchor, video.search_demand) == ("Halo Effect", "not_found")


async def test_a_planned_idea_refused_twice_does_not_stop_the_channel(env, monkeypatch, plan):
    plan(MP)
    bad = {"hook": "one two three four five"}
    _, claude = await _run(env, monkeypatch, [brief("Halo Effect", "decision_psychology", thumbnail=bad)] * 2
                           + [brief("Sunk Cost Fallacy", "decision_psychology")])
    assert len(claude.calls) == 3 and "## Planned idea" not in claude.calls[2]["prompt"]
    assert await _reasons(env) == ["idea_gen"]  # not marked as made: it is tried again next time


def test_a_channel_without_the_file_has_no_plan():
    assert REAL_LOAD_PLANNED("line_item") == []


@pytest.mark.parametrize("slug", SLUGS)
def test_the_real_list_fits_the_channels_rules(slug):
    ideas = REAL_LOAD_PLANNED(slug)
    assert ideas and all(i.evidence and i.angle and i.hook for i in ideas)
    for i in ideas:
        assert i.title.casefold().replace("-", " ").startswith(i.search_term.casefold()), i.id
        assert "quietly" not in i.title.casefold() and idea_gen._term_refusal({"search_term": i.search_term}) is None
    if slug == "mind_patterns":
        concepts = C.load_concepts(slug)
        areas = {s["name"]: s["area"] for s in C.active_sub_niches(slug)}
        found = [C.find(concepts, i.concept) for i in ideas]
        assert None not in found and len({c.name for c in found}) == len(ideas)
        for i, c in zip(ideas, found):
            assert areas[i.sub_niche] == c.area and C.find([c], i.search_term) is c, i.id
    else:
        rules = load_actor_rules(slug)
        assert all(i.main_actor for i in ideas)
        assert {i.sub_niche for i in ideas} <= set(idea_gen._sub_niche_names(slug))
        assert not [(a.id, b.id) for n, a in enumerate(ideas) for b in ideas[:n] if same_actor(a.main_actor, b.main_actor, rules)]
