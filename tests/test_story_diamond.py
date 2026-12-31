"""Spec 0028 - Story Diamond: the prompts, the answer field, the code check, the history line, the
rewrite request, and the measurement window's second restart (migration 0040).

Uses the aiosqlite harnesses of tests/test_script_gen_format.py and tests/test_scorecard.py."""

import importlib.util
import json
import re
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
import sqlalchemy as sa

from services.script_gen import generator as script_gen
from shared import format_rules as F
from shared import measurement as m
from shared import story_diamond as D
from shared.models import MeasurementWindow, VideoState
from tests.test_scorecard import env as score_env  # noqa: F401 - the fixture
from tests.test_script_gen_format import DL_SOURCES, answer, dl_script, env, mp_script  # noqa: F401 - the fixture

assert env and score_env

SLUGS = ("mind_patterns", "delta_ledger")
SCRIPT = ("You paid for the gym, but you never go. " + "word " * 80
          + "That habit costs you \u201ca whole summer\u201d of evenings. "
          "Arkes and Blumer found it in 1985. Cancel it tonight.")
GOOD = {"value": "Cancel it tonight.", "emotion": 'That habit costs you "a whole summer" of evenings.',
        "curiosity": "You paid for the gym, but you never go.", "proof": "Arkes and Blumer found it in 1985."}


def _prompt(slug):
    return re.sub(r"\s+", " ", script_gen._prompt_path(slug).read_text(encoding="utf-8"))


# --- CB-1, CB-2, PB-4: the prompts ---------------------------------------------------------------


@pytest.mark.parametrize("slug, emotion, proof", [
    ("mind_patterns", "what the pattern costs them", "the researcher, study or effect the brief's concept source names"),
    ("delta_ledger", "the gap between the claim and the record costs someone", "a named, checkable source with its figure"),
])
def test_both_prompts_define_the_corners(slug, emotion, proof):
    text = _prompt(slug)
    for corner in ("**Value**", "**Emotion**", "**Curiosity**", "**Proof**", "`story_diamond`"):
        assert corner in text, corner
    assert emotion in text and proof in text
    assert "**within the first 75 words** and closed before the end" in text
    assert "emotion and proof come before the script's closing line" in text
    assert "copied word for word" in text


@pytest.mark.parametrize("slug", SLUGS)
def test_both_prompts_forbid_invention(slug):
    text = _prompt(slug)
    assert "Never invent a figure, a result, a quote or a testimony to fill a corner." in text
    assert "Never name or announce the corners in the narration" in text


def test_the_opening_figure_must_test_the_claim():
    text = _prompt("delta_ledger")  # A-2: 6 of 8 real openings passed the number check without it
    assert "It is the claim's own figure or the figure that tests the claim" in text
    assert "State the testing figure itself; do not promise it" in text
    assert "the structure still decides when the verdict and the strongest evidence come" in text


def test_a_claim_without_any_figure_can_pass_honestly():
    text = _prompt("delta_ledger")
    example = "Acme says AI now does the work, with zero figures attached"
    assert example in text  # the prompt's own way out passes the code check
    assert F.hook_breaks(example + ". The rest follows.", number_first=True) == []
    assert "holds no such figure**, never invent one" in text
    assert "Never say that a company publishes no figure, or that a document was checked" in text


@pytest.mark.parametrize("slug", SLUGS)
def test_the_structure_still_decides_the_order(slug):
    text = _prompt(slug)
    assert "The structure's first step sets the form of the opening" in text
    assert "the episode structure decides where each one sits" in text
    assert "not necessarily a question" in text


# --- CB-3, CB-5: the answer field ----------------------------------------------------------------


def test_the_answer_schema_asks_for_the_four_sentences():
    for with_sources in (False, True):
        field = script_gen._schema(with_sources)["properties"]["story_diamond"]
        assert set(field["properties"]) == set(D.CORNERS)


def test_no_required_list_names_a_corner():
    # The Claude CLI returns an answer that breaks a constraint as empty output (Known traps).
    for with_sources in (False, True):
        schema = script_gen._schema(with_sources)
        assert "story_diamond" not in schema["required"]
        field = schema["properties"]["story_diamond"]
        assert "required" not in field
        assert all(set(p) == {"type", "description"} for p in field["properties"].values())


# --- CB-4: the check -----------------------------------------------------------------------------


def test_copies_that_differ_only_in_typography_hold():
    assert D.check(SCRIPT, GOOD) == {c: "" for c in D.CORNERS}


@pytest.mark.parametrize("in_script, copy", [
    ("It costs you \u2014 every week.", "It costs you\u2014every week."),
    ("It costs you\u2014every week.", "It costs you - every week."),
    ("It costs you every week.", "\u2014 It costs you every week."),
    ("You wait\u2026 and pay.", "You wait... and pay."),
    ("You wait\u2026and pay.", "You wait ... and pay."),
])
def test_dash_and_ellipsis_spacing_do_not_matter(in_script, copy):
    assert D.check(f"First. {in_script} Last.", {"value": copy})["value"] == ""


def test_a_spaced_dash_counts_as_the_scripts_own_word():
    # 74 words, one of them a lone dash: the sentence begins at word 75.
    script = " ".join(["word"] * 73 + ["\u2014"]) + " Nobody expected this."
    assert D.check(script, {"curiosity": "Nobody expected this."})["curiosity"] == ""
    assert D.check("word " + script, {"curiosity": "Nobody expected this."})["curiosity"].startswith("begins at word 76")


def test_check_finds_each_problem():
    result = D.check(SCRIPT, {**GOOD, "proof": "Kahneman proved it in 1990.", "emotion": "  ", "value": 3})
    assert result["proof"] == "the named sentence is not in the script"
    assert result["emotion"] == result["value"] == "no sentence named"
    assert result["curiosity"] == ""
    late = D.check(SCRIPT, {**GOOD, "curiosity": GOOD["proof"]})
    assert "after the first 75" in late["curiosity"]


@pytest.mark.parametrize("corners", [None, "text", ["a"], {}])
def test_anything_else_is_four_missing_corners(corners):
    assert set(D.check(SCRIPT, corners).values()) == {"no sentence named"}


@pytest.mark.parametrize("before, ok", [(74, True), (75, False)])
def test_curiosity_boundary_word_75_and_76(before, ok):
    # "The" first: a leading article must not shift the count.
    script = " ".join(["The"] + ["word"] * (before - 1)) + " Nobody expected this. More words."
    assert (D.check(script, {"curiosity": "Nobody expected this."})["curiosity"] == "") is ok


def test_a_part_of_a_word_is_not_a_match():
    assert D.check("A big party started.", {"value": "art started"})["value"]


async def test_history_line_names_the_corners(env):
    await env.add("mind_patterns")
    script = mp_script()
    corners = {"curiosity": "Sunk cost fallacy keeps you in a job you hate.", "proof": "Never written."}
    _, _, video, [reason] = await env.run([{**answer(script), "story_diamond": corners}])
    assert video.state == VideoState.SCRIPTED
    assert "word_count=1250" in reason
    assert "curiosity ok" in reason and "value missing (no sentence named)" in reason
    assert "proof missing (the named sentence is not in the script)" in reason


async def test_a_rejected_script_has_the_corners_in_its_history_too(env):
    await env.add("mind_patterns")
    _, _, video, [reason] = await env.run([answer(mp_script(300)), answer(mp_script(300))])
    assert video.state == VideoState.REJECTED and "story diamond: value missing" in reason


# --- CB-5, PB-2: a missing corner costs nothing --------------------------------------------------


async def test_a_missing_corner_alone_costs_nothing(env):
    await env.add("mind_patterns")
    wrong = {"value": "Not in the script.", "emotion": "", "curiosity": "Nor this.", "proof": "Nor that."}
    _, claude, video, _ = await env.run([{**answer(mp_script()), "story_diamond": wrong}])
    assert len(claude.prompts) == 1 and video.state == VideoState.SCRIPTED


async def test_an_answer_without_the_field_is_accepted(env):
    await env.add("delta_ledger", anchor="Nvidia's data-center claim", main_actor="Nvidia")
    _, claude, video, _ = await env.run([answer(dl_script(), sources=DL_SOURCES)])
    assert len(claude.prompts) == 1 and video.state == VideoState.SCRIPTED


async def test_a_rewrite_lists_the_missing_corners(env):
    await env.add("mind_patterns")
    short = {**answer(mp_script(500)), "story_diamond": {"curiosity": "Sunk cost fallacy keeps you in a job you hate."}}
    _, claude, _, _ = await env.run([short, answer(mp_script())])
    rewrite = claude.prompts[1]
    section = rewrite.split("## Also missing from the Story Diamond", 1)[1]
    assert "- proof: no sentence named" in section and "- curiosity" not in section
    assert rewrite.index("length: 500 words") < rewrite.index("## Also missing from the Story Diamond")


async def test_a_rewrite_with_all_corners_has_no_corner_section(env):
    await env.add("mind_patterns")
    opening = "Sunk cost fallacy keeps you in a job you hate."
    short = {**answer(mp_script(500)), "story_diamond": {c: opening for c in D.CORNERS}}
    _, claude, _, _ = await env.run([short, answer(mp_script())])
    assert "Also missing from the Story Diamond" not in claude.prompts[1]


# --- CB-6: the window's second restart -----------------------------------------------------------


def _migration():
    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0040_story_diamond_window.py"
    spec = importlib.util.spec_from_file_location("migration_0040", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


OLD = dict(start=date(2026, 12, 21), reason=m.RESTART_REASON, recorded_on=date(2026, 12, 17))


@pytest.fixture
def windows():
    engine = sa.create_engine("sqlite://")
    MeasurementWindow.__table__.create(engine)
    with engine.begin() as conn:
        conn.execute(MeasurementWindow.__table__.insert().values(id=uuid.uuid4(), **OLD))
        yield conn
    engine.dispose()


def _rows(conn):
    t = MeasurementWindow.__table__.c
    return [tuple(r) for r in conn.execute(sa.select(t.start, t.reason, t.recorded_on).order_by(t.start))]


@pytest.mark.parametrize("deploy_day, start", [
    (date(2026, 12, 25), date(2026, 12, 28)), (date(2026, 12, 27), date(2026, 12, 28)),
    (date(2026, 12, 28), date(2027, 1, 4)),  # a Monday deploy: the next Monday
])
def test_migration_records_the_restart(windows, deploy_day, start):
    migration = _migration()
    migration.apply(windows, deploy_day)
    assert _rows(windows) == [tuple(OLD.values()), (start, migration.REASON, deploy_day)]
    assert start == m.restart_start(deploy_day)
    migration.revert(windows)
    assert _rows(windows) == [tuple(OLD.values())]


def test_migration_on_the_same_monday_updates_the_row(windows):
    migration = _migration()
    migration.apply(windows, date(2026, 12, 18))
    [(start, reason, recorded_on)] = _rows(windows)
    assert (start, recorded_on) == (OLD["start"], OLD["recorded_on"])  # A-1: the first deploy day stays
    assert reason.startswith(m.RESTART_REASON) and reason.endswith(migration.REASON)
    migration.revert(windows)
    assert _rows(windows) == [tuple(OLD.values())]


async def test_scorecard_states_the_second_restart(score_env):
    reason = _migration().REASON
    await score_env.channel()
    async with score_env.factory() as s:
        s.add(MeasurementWindow(id=uuid.uuid4(), **OLD))
        s.add(MeasurementWindow(id=uuid.uuid4(), start=date(2026, 12, 28), reason=reason,
                                recorded_on=date(2026, 12, 25)))
        await s.commit()
    assert await score_env.run(datetime(2027, 1, 4, 6, 0, tzinfo=timezone.utc)) == "sent"
    text = score_env.sent[-1]
    assert "Window restarted: 2026-12-28 - 2027-02-21 (was from 2026-12-21)" in text and reason in text


def test_the_rewrite_request_is_still_valid_json_with_the_field():
    previous = {**answer("a b"), "story_diamond": GOOD}
    text = script_gen._rewrite_prompt("p", previous, ["x"], None)
    assert json.loads(text.split("```json\n", 1)[1].split("\n```", 1)[0]) == previous
