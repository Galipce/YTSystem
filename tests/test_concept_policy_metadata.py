"""Spec 0013 — concept-first long-form titles and the source line (AC-7, AC-8, AC-9), the
uploader's re-check, and a sub-niche without a playlist (AC-1)."""

import copy
from types import SimpleNamespace

import pytest

from services.metadata_gen import generator as metadata_gen
from services.uploader import generator as uploader
from shared import concepts as C
from shared import youtube_metadata as ym
from shared.models import VideoState
from tests.test_metadata_validation_gen import ScriptedLLM, REAL_LOCALIZATIONS
from tests.test_synthetic_media_disclosure import _assembled_video, _FakeSession, _wire

SUNK = C.find(C.load_concepts("mind_patterns"), "Sunk Cost Fallacy")
LOSS = C.find(C.load_concepts("mind_patterns"), "Loss Aversion")  # the harness video's concept
LINE = SUNK.source_line


def video(titles, description=f"Text.\n\n{LINE}", shorts_title="Hook first", shorts_description=f"Short.\n\n{LINE}",
          localizations=None):
    return SimpleNamespace(
        title="t", metadata_titles=[{"text": t, "keyword": ""} for t in titles],
        metadata_description=description, metadata_tags=[], metadata_chapters=None,
        shorts_title=shorts_title, shorts_description=shorts_description, shorts_segment="seg",
        youtube_video_id=None, localizations=localizations,
    )


def title_breaks(title):
    return [b for b in ym.policy_breaks(video([title]), SUNK) if b.field.startswith("title_variants")]


@pytest.mark.parametrize("title", [
    "Sunk Cost Fallacy: Why You Stay in a Job You Hate",
    "sunk cost fallacy: Why You Stay in a Job You Hate",
    "The Sunk Cost Fallacy: Why You Stay in a Job You Hate",
    "Sunk Cost Effect: Why You Stay in a Job You Hate",  # a listed alias
])
def test_concept_first_titles(title):
    assert title_breaks(title) == []


@pytest.mark.parametrize("title", [
    "Why You Stay in a Job You Hate — Sunk Cost Fallacy",
    "Why You Stay in a Job You Hate",
    "Sunk Cost Fallacy - Why You Stay in a Job You Hate",  # no ": "
    "Sunk Cost Fallacy:",  # nothing for the viewer after the colon
])
def test_concept_last_or_missing_titles_break(title):
    assert title_breaks(title), title


def test_every_variant_is_checked():
    v = video(["Sunk Cost Fallacy: Why You Stay", "Why You Stay — Sunk Cost Fallacy"])
    assert [b.field for b in ym.policy_breaks(v, SUNK)] == ["title_variants[1].text"]


def test_shorts_title_may_open_with_hook():
    v = video(["Sunk Cost Fallacy: Why You Stay in a Job You Hate"], shorts_title="You'd quit if this were free")
    assert ym.policy_breaks(v, SUNK) == []


def test_source_line_required_everywhere():
    good = ["Sunk Cost Fallacy: Why You Stay"]
    assert ym.policy_breaks(video(good, localizations={"de": {"title": "x", "description": f"Text\n\n{LINE}"}}), SUNK) == []
    fields = lambda v: [b.field for b in ym.policy_breaks(v, SUNK)]
    assert fields(video(good, description="No line")) == ["description"]
    assert fields(video(good, shorts_description="No line")) == ["shorts_description"]
    assert fields(video(good, localizations={"de": {"title": "x", "description": "Quelle: übersetzt"}})) == [
        "localizations.de.description"]
    wrong = video(good, description=f"Text\n\n{LOSS.source_line}")
    [b] = ym.policy_breaks(wrong, SUNK)
    assert b.field == "description" and "not the concept's entry" in b.rule
    # and it blocks: validate counts it as hard
    result = ym.validate(wrong, concept=SUNK)
    assert result["status"] == "blocked" and result["concept"] == "Sunk Cost Fallacy"


def test_a_concept_not_on_the_list_blocks():
    assert [b.field for b in ym.policy_breaks(video(["x"]), None)] == ["concept_anchor"]


# --- metadata_gen: the system writes the line; a break gets one rewrite, then REJECTED ------

CONCEPT_FIRST = {
    "title_variants": [
        {"text": "Loss Aversion: Why Losing Hurts Twice", "keyword": "why losing hurts", "rationale": "r"},
        {"text": "Loss Aversion: Why You Keep a Bad Deal", "keyword": "why losing hurts", "rationale": "r"},
    ],
    "description": "Why losing hurts, explained. More.\nSource: Someone (2020), Invented Book\n#psychology #money #mind",
    "tags": [f"tag{i}" for i in range(12)],
    "chapters": [{"scene_index": 0, "label": "Start"}, {"scene_index": 1, "label": "Middle"}],
    "shorts_title": "Why a loss stings more",
    "shorts_description": "Why we fear losing.",
}
LOCAL = {"de": {"title": "Verlustaversion", "description": "Text"}}


async def _run(monkeypatch, main, local=(LOCAL, LOCAL)):
    v = _assembled_video()  # Mind Patterns, concept_anchor "loss aversion"
    session = _FakeSession(v)
    _wire(monkeypatch, session)
    monkeypatch.setattr(metadata_gen, "load_concepts", C.load_concepts)  # topic rules on (the harness turns them off)
    llm = ScriptedLLM(main, local)
    monkeypatch.setattr(metadata_gen, "LLMClient", llm)
    monkeypatch.setattr(metadata_gen, "_generate_localizations", REAL_LOCALIZATIONS)
    await metadata_gen.run_metadata_gen()
    return v, session, llm


async def test_model_source_line_replaced(monkeypatch):
    v, _, llm = await _run(monkeypatch, [CONCEPT_FIRST])
    assert [c[0] for c in llm.calls] == ["main", "local"]
    assert "Invented Book" not in v.metadata_description
    assert v.metadata_description.endswith(LOSS.source_line)
    assert v.shorts_description.endswith(LOSS.source_line)
    assert v.localizations["de"]["description"].endswith(LOSS.source_line)
    assert "Source:" not in llm.calls[1][1]  # the translator never sees it
    assert v.metadata_validation["status"] != "blocked" and v.metadata_validation["concept"] == "Loss Aversion"
    assert v.state == VideoState.PENDING_REVIEW


async def test_policy_break_rejected_after_one_rewrite(monkeypatch):
    concept_last = copy.deepcopy(CONCEPT_FIRST)
    concept_last["title_variants"][0]["text"] = "Why Losing Hurts Twice — Loss Aversion"
    v, session, llm = await _run(monkeypatch, [concept_last, concept_last])
    assert [c[0] for c in llm.calls].count("main") == 2  # exactly one rewrite
    assert "title_variants[0].text: does not start with the concept" in llm.calls[1][1]
    assert v.metadata_validation["status"] == "blocked"
    assert v.state == VideoState.REJECTED


async def test_policy_break_fixed_by_the_rewrite_passes(monkeypatch):
    concept_last = copy.deepcopy(CONCEPT_FIRST)
    concept_last["title_variants"][0]["text"] = "Why Losing Hurts Twice — Loss Aversion"
    v, _, llm = await _run(monkeypatch, [concept_last, CONCEPT_FIRST])
    assert v.state == VideoState.PENDING_REVIEW


async def test_mind_patterns_uses_the_v3_prompt():
    # Spec 0024 (plan R-7): v3 is what a video made before 0024 (no search term) still gets.
    assert metadata_gen._prompt_path("mind_patterns", searched=False).name == "mind_patterns_v3.md"
    # Plan 0017, A-1: Delta Ledger moved to v3 (actor titles, the system's Sources block); v2 stays in place.
    assert metadata_gen._prompt_path("delta_ledger", searched=False).name == "delta_ledger_v3.md"
    assert (metadata_gen._prompt_path("delta_ledger").parent / "delta_ledger_v2.md").exists()
    text = metadata_gen._prompt_path("mind_patterns", searched=False).read_text(encoding="utf-8")
    assert "Sunk Cost Fallacy: Why You Stay in a Job You Hate" in text
    assert 'Never write a\n  line that starts with "Source:"' in text


# --- uploader: a policy break never uploads ---------------------------------------------------


class _Session:
    pass


async def test_uploader_refuses_policy_break(monkeypatch):
    async def get_channel(session, channel_id):
        return SimpleNamespace(slug="mind_patterns")

    monkeypatch.setattr(uploader, "get_channel", get_channel)
    v = video(["Why You Stay — Sunk Cost Fallacy"])
    v.channel_id = None
    v.metadata_validation = {"status": "passed", "hard": [], "warnings": [], "concept": "Sunk Cost Fallacy"}
    concept = await uploader._topic_concept(_Session(), v)
    assert concept == SUNK
    assert uploader._upload_breaks(v, concept) == [
        'title_variants[0].text: does not start with the concept - expected "Sunk Cost Fallacy: <what it means for the viewer>"']
    # metadata made before spec 0013 (no concept recorded) keeps today's checks only
    v.metadata_validation = {"status": "passed", "hard": [], "warnings": []}
    assert await uploader._topic_concept(_Session(), v) is ym.OFF
    assert uploader._upload_breaks(v, ym.OFF) == []


async def test_sub_niche_without_playlist_is_not_an_error():
    added = []

    class Client:
        async def add_video_to_playlist(self, video_id, playlist_id):
            added.append(playlist_id)

    channel = SimpleNamespace(slug="mind_patterns", youtube_playlist_id_all_episodes="PLall")
    await uploader._add_to_playlist(Client(), channel, "vid", sub_niche="money_psychology")
    assert added == ["PLall"]


async def test_concept_not_on_the_list_rejected_without_a_request(monkeypatch):
    """Review round 1, L-2: no metadata or translation request for a video that cannot pass."""
    v = _assembled_video()
    v.concept_anchor = "Learned helplessness in depression"
    session = _FakeSession(v)
    _wire(monkeypatch, session)
    monkeypatch.setattr(metadata_gen, "load_concepts", C.load_concepts)
    llm = ScriptedLLM([], [])
    monkeypatch.setattr(metadata_gen, "LLMClient", llm)
    await metadata_gen.run_metadata_gen()
    assert llm.calls == []
    assert v.state == VideoState.REJECTED
    assert v.metadata_validation["status"] == "blocked"
    assert v.metadata_validation["hard"] == ["concept_anchor: not on the channel's trusted concept list"]
    assert "no Claude request" in session.added[-1].reason


@pytest.mark.parametrize("name, title", [
    ("Parkinson's Law", "Parkinson’s Law: Why Your Day Fills Up"),
    ("Yerkes-Dodson Law", "Yerkes–Dodson Law: Why a Little Pressure Helps"),
    ("Peak-End Rule", "The Peak—End Rule: Why You Remember the Ending"),
])
def test_typographic_apostrophes_and_dashes_match(name, title):
    """Review round 1, L-3."""
    concept = C.find(C.load_concepts("mind_patterns"), name)
    assert C.title_starts_with_concept(title, concept)


# --- Spec 0024 (AC-4): a Mind Patterns video with a search term leads with the term ------------

def test_a_term_video_is_not_held_to_concept_colon_titles():
    v = video(["Sunk Cost Fallacy Is Why You Stay in a Job You Hate"])
    v.search_term = "sunk cost fallacy"
    assert ym.policy_breaks(v, SUNK) == []  # no ": " needed; the source line rule still applies
    v.metadata_description = "Text without the line"
    assert [b.field for b in ym.policy_breaks(v, SUNK)] == ["description"]
    v.metadata_titles[0]["text"] = "Why You Stay in a Job You Hate"
    assert [str(b) for b in ym.search_breaks(v, ym.Search("sunk cost fallacy"))] == [
        'title_variants[0].text: does not start with the search term ("sunk cost fallacy")']


def test_a_video_without_a_term_keeps_concept_first_titles():
    assert title_breaks("Why You Stay in a Job You Hate")  # unchanged for videos made before 0024
