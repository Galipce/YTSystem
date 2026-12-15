"""Spec 0024 (Requirements 2-3, AC-2, AC-3, AC-3b) - every long-form idea records a target search
term; each idea whose term YouTube does not suggest is one failed attempt; after 3 the first
attempt's idea is used and marked "not_found"; a suggestion source that does not answer counts
no attempt and the idea is used, marked "not_checked". The daily cadence still produces a video.

run_idea_gen against aiosqlite with the real channel lists (the harness of
tests/test_idea_gen_concepts.py); Claude and the suggestion source are fakes."""

import logging

import pytest
from sqlalchemy import select

from services.idea_gen import generator as idea_gen
from shared import search_demand as sd
from shared.models import Video
from tests.test_idea_gen_actors import _delta_ledger, dl_brief
from tests.test_idea_gen_concepts import NOW, FakeClaude, brief, env  # noqa: F401 - the fixture


class Suggestions:
    """A fake suggestion source: `searched` terms get a suggestion that starts with them; a
    term mapped to an exception raises it."""

    def __init__(self, searched=(), errors=None):
        self.searched = {t.lower() for t in searched}
        self.errors = errors or {}
        self.asked = []

    async def __call__(self, term):
        self.asked.append(term)
        if term in self.errors:
            raise self.errors[term]
        return [f"{term} explained"] if term.lower() in self.searched else ["something else"]


async def _run(env, monkeypatch, answers, suggestions):
    claude = FakeClaude(answers)
    monkeypatch.setattr(idea_gen, "LLMClient", claude)
    monkeypatch.setattr(sd, "fetch_suggestions", suggestions)
    result = await idea_gen.run_idea_gen(env.channel_id, now=NOW)
    async with env.factory() as s:
        videos = (await s.execute(select(Video))).scalars().all()
    return result, claude, videos


# --- AC-2: the term is recorded on both channels ------------------------------------------------

async def test_a_mind_patterns_idea_records_the_concept_name_as_its_term(env, monkeypatch):
    result, claude, [video] = await _run(env, monkeypatch, [brief("Sunk Cost Fallacy", "decision_psychology")],
                                         Suggestions(searched=["Sunk Cost Fallacy"]))
    assert "search_term" in claude.calls[0]["schema"]["required"]
    assert (video.search_term, video.search_demand) == ("Sunk Cost Fallacy", sd.FOUND)
    assert str(video.id) == result and env.scripts


async def test_a_delta_ledger_idea_records_its_company_term(env, monkeypatch):
    await _delta_ledger(env)
    result, claude, [video] = await _run(env, monkeypatch, [dl_brief("TSMC", search_term="tsmc arizona")],
                                         Suggestions(searched=["tsmc arizona"]))
    assert "search_term" in claude.calls[0]["schema"]["required"]
    assert (video.search_term, video.search_demand, video.main_actor) == ("tsmc arizona", sd.FOUND, "TSMC")


async def test_a_mind_patterns_term_that_is_not_the_concept_is_refused(env, monkeypatch, caplog):
    caplog.set_level(logging.WARNING)
    result, claude, [video] = await _run(
        env, monkeypatch,
        [brief("Sunk Cost Fallacy", "decision_psychology", search_term="why we waste money"),
         brief("Sunk Cost Fallacy", "decision_psychology", search_term="sunk cost fallacy")],
        Suggestions(searched=["sunk cost fallacy"]))
    assert len(claude.calls) == 2 and "is not the concept's name" in claude.calls[1]["prompt"]
    assert video.search_term == "sunk cost fallacy"


@pytest.mark.parametrize("term, reason", [("", "no search term named"),
                                          ("the six biggest chip fabs in arizona", "has 7 words")])
async def test_a_delta_ledger_term_must_be_short_and_present(env, monkeypatch, term, reason):
    await _delta_ledger(env)
    result, claude, [video] = await _run(env, monkeypatch,
                                         [dl_brief("TSMC", search_term=term), dl_brief("Intel", search_term="intel 18a")],
                                         Suggestions(searched=["intel 18a"]))
    assert reason in claude.calls[1]["prompt"] and video.search_term == "intel 18a"


# --- AC-3: 0, 1 and 3 failed attempts --------------------------------------------------------------

async def test_zero_failures_uses_the_first_idea(env, monkeypatch):
    suggestions = Suggestions(searched=["Mental Accounting"])
    result, claude, [video] = await _run(env, monkeypatch, [brief("Mental Accounting", "money_psychology")], suggestions)
    assert len(claude.calls) == 1 and suggestions.asked == ["Mental Accounting"]
    assert video.search_demand == sd.FOUND


async def test_one_failure_tries_another_concept(env, monkeypatch, caplog):
    caplog.set_level(logging.WARNING)
    suggestions = Suggestions(searched=["Mental Accounting"])
    result, claude, [video] = await _run(env, monkeypatch, [brief("Sunk Cost Fallacy", "decision_psychology"),
                                                            brief("Mental Accounting", "money_psychology")], suggestions)
    assert len(claude.calls) == 2
    second = claude.calls[1]
    assert "Sunk Cost Fallacy" not in second["schema"]["properties"]["concept_anchor"]["enum"]  # R-5: the others
    assert "no search demand" in second["prompt"] and "- Sunk Cost Fallacy" in second["prompt"]
    assert (video.concept_anchor, video.search_demand) == ("Mental Accounting", sd.FOUND)
    assert "search attempt 1 of 3" in caplog.text


async def test_three_failures_use_the_first_idea_marked_not_found(env, monkeypatch, caplog):
    caplog.set_level(logging.WARNING)
    suggestions = Suggestions()  # nothing is searched
    result, claude, videos = await _run(env, monkeypatch, [brief("Sunk Cost Fallacy", "decision_psychology"),
                                                           brief("Mental Accounting", "money_psychology"),
                                                           brief("Endowment Effect", "money_psychology")], suggestions)
    assert len(claude.calls) == 3 and len(suggestions.asked) == 3
    [video] = videos
    assert (video.concept_anchor, video.search_term, video.search_demand) == (
        "Sunk Cost Fallacy", "Sunk Cost Fallacy", sd.NOT_FOUND)
    assert result == str(video.id) and env.scripts, "the cadence still produces the video"
    assert "no searched term in 3 attempts" in caplog.text


async def test_three_failures_on_delta_ledger_use_the_first_idea(env, monkeypatch):
    await _delta_ledger(env)
    result, claude, [video] = await _run(env, monkeypatch,
                                         [dl_brief("TSMC", search_term="tsmc fab x"), dl_brief("Intel", search_term="intel q"),
                                          dl_brief("AMD", search_term="amd z")], Suggestions())
    assert len(claude.calls) == 3
    assert "- tsmc fab x" in claude.calls[2]["prompt"] and "- intel q" in claude.calls[2]["prompt"]
    assert (video.main_actor, video.search_term, video.search_demand) == ("TSMC", "tsmc fab x", sd.NOT_FOUND)


async def test_a_later_attempt_refused_twice_still_uses_the_first_idea(env, monkeypatch):
    # Production never stops for a missing search demand (Requirement 3): the first idea passed
    # every refusal, so it is used even when the second attempt finds no acceptable idea.
    result, claude, [video] = await _run(env, monkeypatch, [brief("Sunk Cost Fallacy", "decision_psychology"),
                                                            brief("Not A Concept", "money_psychology"),
                                                            brief("Not A Concept", "money_psychology")], Suggestions())
    assert len(claude.calls) == 3
    assert (video.concept_anchor, video.search_demand) == ("Sunk Cost Fallacy", sd.NOT_FOUND)


# --- AC-3b: the source does not answer ----------------------------------------------------------

@pytest.mark.parametrize("error", [TimeoutError("timed out"), sd.SuggestionsUnavailable("403"),
                                   RuntimeError("connection reset")])
async def test_no_answer_counts_no_attempt_and_the_idea_is_used(env, monkeypatch, error):
    suggestions = Suggestions(errors={"Sunk Cost Fallacy": error})
    result, claude, [video] = await _run(env, monkeypatch, [brief("Sunk Cost Fallacy", "decision_psychology")],
                                         suggestions)
    assert len(claude.calls) == 1  # no further attempt
    assert (video.search_term, video.search_demand) == ("Sunk Cost Fallacy", sd.NOT_CHECKED)
    assert env.scripts


async def test_no_answer_after_a_failed_attempt_uses_that_idea(env, monkeypatch):
    suggestions = Suggestions(errors={"Mental Accounting": TimeoutError("timed out")})
    result, claude, [video] = await _run(env, monkeypatch, [brief("Sunk Cost Fallacy", "decision_psychology"),
                                                            brief("Mental Accounting", "money_psychology")], suggestions)
    assert len(claude.calls) == 2
    assert (video.concept_anchor, video.search_demand) == ("Mental Accounting", sd.NOT_CHECKED)


def test_the_prompts_ask_for_the_search_term():
    for slug, version in (("mind_patterns", "v4"), ("delta_ledger", "v5")):
        path = idea_gen._prompt_path(slug)
        assert path.name == f"{slug}_{version}.md"
        text = path.read_text(encoding="utf-8")
        assert "**Search term** (`search_term`)" in text and "spec 0024" in text
