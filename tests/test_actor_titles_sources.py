"""Spec 0017 — Delta Ledger's titles (AC-5, AC-6, AC-7), one rewrite then rejected (AC-8), the
system's "Sources:" block everywhere and last (AC-9), a missing or different block never reaches
review or upload (AC-10), and Mind Patterns unchanged (AC-12).

metadata_gen runs on the harness of tests/test_synthetic_media_disclosure.py with the channel
switched to Delta Ledger; Claude is scripted."""

import copy
import uuid
from types import SimpleNamespace

import pytest

from services.metadata_gen import generator as metadata_gen
from services.uploader import generator as uploader
from shared import actors as A
from shared import youtube_metadata as ym
from shared.models import VideoState
from tests.test_metadata_validation_gen import REAL_LOCALIZATIONS, ScriptedLLM
from tests.test_synthetic_media_disclosure import _assembled_video, _FakeSession, _wire
from tests.test_upload_guard import _card, _render

LINES = ["Nvidia, FY2026 Q3 10-Q", "TSMC, Q3 2026 earnings call",
         "U.S. Census Bureau, Annual Capital Expenditures Survey 2025"]
BLOCK = A.sources_block(LINES)
RULES = A.load_actor_rules("delta_ledger")


def topic(recent=(), actor="Nvidia", lines=LINES):
    return ym.Topic(actor=actor, sources=tuple(lines), recent_titles=tuple(recent), rules=RULES)


def video(titles, shorts_title="The hiring reversal", description=f"Text.\n\n{BLOCK}",
          shorts_description=f"Short.\n\n{BLOCK}", localizations=None, chapters=None, sources=LINES):
    return SimpleNamespace(
        title="t", metadata_titles=[{"text": t, "keyword": ""} for t in titles],
        metadata_description=description, metadata_tags=[], metadata_chapters=chapters,
        shorts_title=shorts_title, shorts_description=shorts_description, shorts_segment="seg",
        youtube_video_id=None, localizations=localizations, sources=sources,
    )


def fields(v, t=None):
    return [b.field + ": " + b.rule for b in ym.actor_breaks(v, t or topic())]


# --- AC-5: the actor within the first 4 words --------------------------------------------

@pytest.mark.parametrize("title", [
    "Why Nvidia Is Rehiring Engineers",
    "Nvidia's $40B Capex Bet",
    "The Real Reason NVIDIA Corp. Missed",  # word 4, a suffix written out
    "Inside the Nvidia Corporation's Plan",
])
def test_actor_within_first_four_words(title):
    assert fields(video([title])) == []


@pytest.mark.parametrize("title", [
    "What Is the Real Nvidia Plan",           # word 5 - the boundary (verify V-1)
    "What Is the Real Reason Nvidia Missed",  # word 6
    "Why Chip Makers Are Rehiring",           # not named at all
])
def test_actor_late_or_missing_is_a_break(title):
    assert fields(video([title])) == [
        'title_variants[0].text: does not name the main actor ("Nvidia") within its first 4 words']


def test_every_variant_and_owner_group():
    v = video(["Why Nvidia Is Rehiring", "Why Chip Makers Are Rehiring"])
    assert [f.split(":")[0] for f in fields(v)] == ["title_variants[1].text"]
    assert fields(video(["Alphabet's Hidden Capex Bill"]), topic(actor="Google")) == []


# --- AC-6: "quietly" -----------------------------------------------------------------------

@pytest.mark.parametrize("word", ["quietly", "Quietly", "QUIETLY"])
def test_quietly_any_case_is_a_break(word):
    assert fields(video([f"Why Nvidia Is {word} Rehiring"])) == ['title_variants[0].text: contains "quietly"']
    assert fields(video(["Why Nvidia Is Rehiring"], shorts_title=f"Nvidia {word} blinked")) == [
        'shorts_title: contains "quietly"']


# --- AC-7: the first 3 words of the last 15 titles ------------------------------------------

def test_opening_repeats_last_fifteen():
    recent = ["Why Intel Lost Its Fab Lead"] + [f"Title number {i} here" for i in range(14)]
    v = video(["why intel, lost? Nvidia's Edge"])
    assert fields(v, topic(recent)) == [  # Nvidia is word 4 - only the opening breaks
        'title_variants[0].text: opens with the same 3 words as a recent title ("Why Intel Lost Its Fab Lead")']
    # The 15th newest still counts.
    assert any("opens with the same 3 words" in f for f in
               fields(video(["Title number 13 Nvidia"]), topic(["x y z"] + recent[1:])))


def test_sixteenth_title_not_counted():
    recent = [f"Title number {i} here" for i in range(15)] + ["Why Nvidia Is Hiring Again"]
    assert fields(video(["Why Nvidia Is Rehiring"]), topic(recent)) == []
    assert fields(video(["Why Nvidia Is Rehiring"]), topic(recent[-1:])) != []


# --- AC-9 / AC-10: the Sources block ---------------------------------------------------------

def test_missing_or_different_block_blocks_review():
    good = ["Why Nvidia Is Rehiring"]
    assert fields(video(good, localizations={"de": {"title": "x", "description": f"Text\n\n{BLOCK}"}})) == []
    assert fields(video(good, description="No block")) == ["description: no Sources block"]
    assert fields(video(good, shorts_description=f"Short.\n\n{A.sources_block(LINES[:2])}")) == [
        "shorts_description: the Sources block is not the script's list"]
    assert fields(video(good, localizations={"de": {"title": "x", "description": "Quellen: übersetzt"}})) == [
        "localizations.de.description: no Sources block"]
    two = LINES[:2]
    v = video(good, description=f"T\n\n{A.sources_block(two)}", shorts_description=f"S\n\n{A.sources_block(two)}",
              sources=two)
    assert fields(v, topic(lines=two)) == ["sources: 2 distinct sources, at least 3"]
    result = ym.validate(video(good, description="No block"), topic=topic())
    assert result["status"] == "blocked" and result["topic"] == "0017"


def test_block_stays_last_after_chapters_and_links():
    v = video(["Why Nvidia Is Rehiring"], chapters=[{"label": "Start", "start_s": 0}, {"label": "Mid", "start_s": 60},
                                                    {"label": "End", "start_s": 120}])
    long = ym.long_description(v)
    assert long == f"Text.\n\n0:00 Start\n1:00 Mid\n2:00 End\n\n{BLOCK}"
    short = ym.short_description(v, "ABCDEFGHIJK")
    assert short == f"Short.\n\nFull video: https://youtube.com/watch?v=ABCDEFGHIJK\n\n#Shorts\n\n{BLOCK}"
    assert fields(v) == []


# --- metadata_gen: the system writes the block; a break gets one rewrite, then REJECTED ------

DL_ANSWER = {
    "title_variants": [
        {"text": "Why Nvidia Is Rehiring Engineers", "keyword": "nvidia rehiring", "rationale": "r"},
        {"text": "Nvidia's $40B Capex Bet, Checked", "keyword": "nvidia rehiring", "rationale": "r"},
    ],
    "description": "Nvidia rehiring, checked against its filings. More.\n#ai #nvidia #tech\n\nSources:\nInvented, by the model",
    "tags": [f"tag{i}" for i in range(12)],
    "chapters": [{"scene_index": 0, "label": "Start"}, {"scene_index": 1, "label": "Middle"}],
    "shorts_title": "The hiring reversal",
    "shorts_description": "Why Nvidia rehired.",
}
LOCAL = {"de": {"title": "Warum Nvidia", "description": "Text"}, "fr": {"title": "Pourquoi Nvidia", "description": "Texte"}}
RECENT = [("Intel", "Why Intel Lost Its Fab Lead"), (None, "The AI Jobs Number Everyone Misreads")]


def dl_video(**over):
    v = _assembled_video()
    v.main_actor, v.sources, v.concept_anchor = "Nvidia", list(LINES), "Nvidia's rehiring claim"
    for k, val in over.items():
        setattr(v, k, val)
    return v


async def _run(monkeypatch, main, local=(LOCAL, LOCAL), v=None):
    v = v or dl_video()
    session = _FakeSession(v)
    _wire(monkeypatch, session)

    async def get_channel(_session, channel_id):
        return SimpleNamespace(slug="delta_ledger", niche="ai")

    recent_calls, replacements = [], []

    async def recent_long_form(_session, channel_id, n, now=None, exclude_id=None):
        recent_calls.append((n, exclude_id))
        return RECENT

    async def trigger(channel_id):
        replacements.append(channel_id)

    monkeypatch.setattr(metadata_gen, "get_channel", get_channel)
    monkeypatch.setattr(metadata_gen, "recent_long_form", recent_long_form)
    monkeypatch.setattr(metadata_gen, "trigger_idea_gen_if_room", trigger)
    llm = ScriptedLLM(main, local)
    monkeypatch.setattr(metadata_gen, "LLMClient", llm)
    monkeypatch.setattr(metadata_gen, "_generate_localizations", REAL_LOCALIZATIONS)
    await metadata_gen.run_metadata_gen()
    return SimpleNamespace(video=v, session=session, llm=llm, recent=recent_calls, replacements=replacements)


async def test_block_identical_everywhere_and_last(monkeypatch):
    r = await _run(monkeypatch, [DL_ANSWER])
    v = r.video
    assert [c[0] for c in r.llm.calls] == ["main", "local"]
    assert r.recent == [(A.TITLE_WINDOW, v.id)]  # the last 15, never itself
    main_prompt = r.llm.calls[0][1]
    assert "Main actor: Nvidia" in main_prompt and "- Why Intel Lost Its Fab Lead" in main_prompt
    assert "Invented, by the model" not in v.metadata_description
    for text in (v.metadata_description, v.shorts_description, *(e["description"] for e in v.localizations.values())):
        assert text.endswith("\n\n" + BLOCK) and text.count("Sources:") == 1
    assert "Sources:" not in r.llm.calls[1][1]  # the translator never sees it
    assert v.metadata_validation["topic"] == "0017" and v.metadata_validation["status"] != "blocked"
    assert v.state == VideoState.PENDING_REVIEW
    # What YouTube receives: chapters and links go before the block.
    assert ym.long_description(v).endswith(BLOCK) and ym.short_description(v, "ABCDEFGHIJK").endswith(BLOCK)


def test_review_page_shows_block():
    card = _card({"status": "passed", "hard": [], "warnings": [], "topic": "0017"})
    card.metadata_description = f"Nvidia rehiring, checked.\n\n{BLOCK}"
    html = _render([card])
    assert "Sources:" in html and all(line in html for line in ["Nvidia, FY2026 Q3 10-Q", "TSMC, Q3 2026 earnings call"])


async def test_one_rewrite_with_all_reasons_then_rejected(monkeypatch):
    bad = copy.deepcopy(DL_ANSWER)
    bad["title_variants"][0]["text"] = "Why Intel Lost the Nvidia Fight"        # actor late + recent opening
    bad["title_variants"][1]["text"] = "Nvidia Quietly Rehired Its Engineers"   # quietly
    r = await _run(monkeypatch, [bad, bad])
    assert [c[0] for c in r.llm.calls].count("main") == 2  # exactly one rewrite
    rewrite = r.llm.calls[1][1]
    for reason in ('title_variants[0].text: does not name the main actor ("Nvidia")',
                   'title_variants[0].text: opens with the same 3 words as a recent title',
                   'title_variants[1].text: contains "quietly"'):
        assert reason in rewrite, reason
    assert r.video.metadata_validation["status"] == "blocked" and r.video.state == VideoState.REJECTED
    assert r.replacements == [r.video.channel_id]  # the next video starts (BR-20)


async def test_rewrite_that_fixes_the_titles_passes(monkeypatch):
    bad = copy.deepcopy(DL_ANSWER)
    bad["title_variants"][0]["text"] = "Why Chip Makers Are Rehiring"
    r = await _run(monkeypatch, [bad, DL_ANSWER])
    assert r.video.state == VideoState.PENDING_REVIEW


@pytest.mark.parametrize("over, reason", [
    ({"sources": LINES[:2]}, "sources: 2 distinct sources, at least 3"),
    ({"sources": None}, "sources: 0 distinct sources, at least 3"),
    ({"main_actor": None}, "main_actor: the idea recorded no main actor"),
])
async def test_missing_sources_or_actor_rejected_without_a_request(monkeypatch, over, reason):
    r = await _run(monkeypatch, [], v=dl_video(**over))
    assert r.llm.calls == []
    assert r.video.state == VideoState.REJECTED
    assert r.video.metadata_validation["status"] == "blocked" and reason in r.video.metadata_validation["hard"][0]
    assert r.replacements == [r.video.channel_id]


def test_v3_prompt_has_no_winning_shape():
    # Spec 0024 (plan R-7): v3 is what a video made before 0024 (no search term) still gets.
    text = metadata_gen._prompt_path("delta_ledger", searched=False).read_text(encoding="utf-8")
    assert metadata_gen._prompt_path("delta_ledger", searched=False).name == "delta_ledger_v3.md"
    assert "winning shape" not in text and "Quietly Rehiring" not in text and "first 4 words" in text
    assert 'Do not write a "Sources:" block' in text


# --- AC-10 at upload ---------------------------------------------------------------------------

async def test_uploader_refuses_without_block(monkeypatch):
    async def get_channel(session, channel_id):
        return SimpleNamespace(slug="delta_ledger")

    monkeypatch.setattr(uploader, "get_channel", get_channel)
    v = video(["Why Nvidia Is Rehiring"], description="Text, the block removed after review")
    v.channel_id, v.main_actor = None, "Nvidia"
    v.metadata_validation = {"status": "passed", "hard": [], "warnings": [], "topic": "0017"}
    t = await uploader._actor_topic(None, v)
    assert t is not None and t.recent_titles == ()  # the 15-title window is not re-checked (plan R-5)
    assert uploader._actor_upload_breaks(v, t) == ["description: no Sources block"]
    v.metadata_description = f"Text.\n\n{BLOCK}"
    v.metadata_titles = [{"text": "Nvidia Quietly Rehired", "keyword": ""}]
    assert uploader._actor_upload_breaks(v, t) == ['title_variants[0].text: contains "quietly"']
    v.metadata_titles = [{"text": "Why Nvidia Is Rehiring", "keyword": ""}]
    assert uploader._actor_upload_breaks(v, t) == []
    # Metadata made before spec 0017 (no mark) keeps today's checks only.
    v.metadata_validation = {"status": "passed", "hard": [], "warnings": []}
    assert await uploader._actor_topic(None, v) is None


# --- AC-12: Mind Patterns unchanged -------------------------------------------------------------

async def test_mind_patterns_unaffected(monkeypatch):
    # Descriptions without sources are byte-for-byte what they were, even with a "Sources:" line.
    mp = video(["Loss Aversion: Why Losing Hurts"], description="Text\n\nSources:\nnot ours", shorts_description="S",
               chapters=[{"label": "A", "start_s": 0}, {"label": "B", "start_s": 61}], sources=None)
    assert ym.long_description(mp) == "Text\n\nSources:\nnot ours\n\n0:00 A\n1:01 B"
    assert ym.short_description(mp, "ABCDEFGHIJK") == "S\n\nFull video: https://youtube.com/watch?v=ABCDEFGHIJK\n\n#Shorts"
    assert A.load_actor_rules("mind_patterns") is None
    # The metadata_gen harness on Mind Patterns: no title rules, no topic mark.
    v = _assembled_video()
    session = _FakeSession(v)
    _wire(monkeypatch, session)
    llm = ScriptedLLM([copy.deepcopy(DL_ANSWER)], [])

    async def no_window(*a, **k):
        raise AssertionError("Mind Patterns has no actor window")

    monkeypatch.setattr(metadata_gen, "recent_long_form", no_window)
    monkeypatch.setattr(metadata_gen, "LLMClient", llm)
    await metadata_gen.run_metadata_gen()
    assert "Title rules" not in llm.calls[0][1]
    assert "topic" not in v.metadata_validation
    assert v.metadata_description == DL_ANSWER["description"]  # nothing added or removed
    assert uploader._upload_breaks(SimpleNamespace(metadata_validation={"status": "blocked", "hard": ["x"]})) == ["x"]


# --- Spec 0024 (AC-4, AC-5): a video with a search term leads with it -----------------------

TERM_ANSWER = copy.deepcopy(DL_ANSWER)
TERM_ANSWER["title_variants"][0]["text"] = "TSMC Arizona: Two Years Late, $12B Over"
TERM_ANSWER["title_variants"][1]["text"] = "TSMC Arizona: The 4nm Yield Gap"


def test_a_term_video_drops_the_actor_and_opening_rules_but_keeps_quietly():
    v = video(["TSMC Arizona: Two Years Late"])
    v.search_term = "tsmc arizona"
    # Nvidia is the main actor but not in the first 4 words; a recent title opens the same way
    assert fields(v, topic(["TSMC Arizona: Two Years Later"])) == []
    v.metadata_titles[0]["text"] = "TSMC Arizona Quietly Slipped"
    assert fields(v) == ['title_variants[0].text: contains "quietly"']


def test_a_video_without_a_term_keeps_spec_0017_title_rules():
    v = video(["What Is the Real Nvidia Plan"])
    v.search_term = None
    assert fields(v) == ['title_variants[0].text: does not name the main actor ("Nvidia") within its first 4 words']


async def _run_term(monkeypatch, answers, recent=()):
    async def recent_titles(session, channel_id, exclude_id):
        return tuple(recent)

    monkeypatch.setattr(metadata_gen, "_recent_titles", recent_titles)
    return await _run(monkeypatch, answers, v=dl_video(search_term="tsmc arizona"))


async def test_a_title_without_the_term_is_refused_and_written_again(monkeypatch):
    bad = copy.deepcopy(TERM_ANSWER)
    bad["title_variants"][1]["text"] = "Why the Arizona Fab Slipped"
    r = await _run_term(monkeypatch, [bad, TERM_ANSWER])
    assert [c[0] for c in r.llm.calls].count("main") == 2
    assert "Search term: tsmc arizona" in r.llm.calls[0][1]
    assert 'title_variants[1].text: does not start with the search term ("tsmc arizona")' in r.llm.calls[1][1]
    assert "v4" in metadata_gen._prompt_path("delta_ledger").name
    assert r.video.state == VideoState.PENDING_REVIEW and r.video.metadata_validation["search"] == "0024"


async def test_a_template_or_a_recent_shape_is_refused_then_rejected(monkeypatch):
    bad = copy.deepcopy(TERM_ANSWER)
    bad["title_variants"][0]["text"] = "TSMC Arizona: Apple Said It Was Ready. What Did the Fab Show?"
    recent = [("Xeon 6: The 4nm Yield Gap", "xeon 6")]
    r = await _run_term(monkeypatch, [bad, bad], recent)
    rewrite = r.llm.calls[1][1]
    assert "- Xeon 6: The 4nm Yield Gap" in r.llm.calls[0][1]
    assert 'matches the title template "<Name> Said/Says' in rewrite
    assert 'title_variants[1].text: has the same shape as a recent title ("Xeon 6: The 4nm Yield Gap")' in rewrite
    assert r.video.state == VideoState.REJECTED


async def test_recent_titles_carry_each_ones_own_term(monkeypatch):
    class Rows:
        def __init__(self, rows):
            self.rows = rows

        def all(self):
            return self.rows

    class Session:
        async def execute(self, query):
            return Rows([("Xeon 6 working title", [{"text": "Xeon 6: The Chip Nobody Ordered"}], "xeon 6")])

    async def recent_long_form(session, channel_id, n, now=None, exclude_id=None):
        assert n == 10 and exclude_id == "me"
        return [("Intel", "Xeon 6: The Chip Nobody Ordered"), (None, "An Old Title")]

    monkeypatch.setattr(metadata_gen, "recent_long_form", recent_long_form)
    assert await metadata_gen._recent_titles(Session(), "ch", "me") == (
        ("Xeon 6: The Chip Nobody Ordered", "xeon 6"), ("An Old Title", None))
