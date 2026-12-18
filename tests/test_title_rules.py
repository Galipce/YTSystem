"""Spec 0024 (Requirements 4-5, AC-4, AC-5) - a long-form title starts with the target search term,
matches neither refused template, and does not share its shape with any of the channel's last 10
long-form titles. Pure functions (shared/title_rules.py) and the metadata break they become
(shared/youtube_metadata.search_breaks)."""

from types import SimpleNamespace

import pytest

from shared import title_rules as tr
from shared import youtube_metadata as ym

# The four December Delta Ledger titles followed the "<Name> Said ... . What Did ...?" template
# (channel audit 2026-12-16). Representative titles in that exact shape - the production rows
# were not readable from the build machine.
DECEMBER_DL = [
    "Nvidia Said Blackwell Was Sold Out. What Did TSMC Ship?",
    "Intel Said 18A Was On Track. What Did the Fab Data Show?",
    "Microsoft Says AI Pays for Itself. Does the Capex Agree?",
    "Meta Said Llama Was Open. What Do the License Terms Say?",
]


# --- AC-4: the title starts with the term ----------------------------------------------------

@pytest.mark.parametrize("title, term, ok", [
    ("TSMC Arizona: The Plant That Ran Late", "tsmc arizona", True),  # match
    ("tsmc ARIZONA: the plant that ran late", "TSMC Arizona", True),  # case-only difference
    ("Why TSMC Arizona Ran Late", "tsmc arizona", False),  # the term in the middle
    ("TSMC Arizona: The Plant That Ran Late", "", False),  # an empty term
    ("TSMC Arizona: The Plant That Ran Late", None, False),
    ("Xeonic Chips Explained", "xeon", False),  # not a whole word
    ("Temporal Discounting", "temporal discounting", True),  # the whole title
    ("Parkinson’s Law at Work", "Parkinson's Law", True),  # typographic apostrophe
])
def test_starts_with_term(title, term, ok):
    assert tr.starts_with_term(title, term) is ok


def _v(*titles, term="tsmc arizona"):
    return SimpleNamespace(metadata_titles=[{"text": t} for t in titles], search_term=term)


def test_a_variant_without_the_term_is_a_break_on_every_variant():
    breaks = [str(b) for b in ym.search_breaks(_v("TSMC Arizona: Two Years Late", "Why the Arizona Fab Slipped"),
                                               ym.Search("tsmc arizona"))]
    assert breaks == ['title_variants[1].text: does not start with the search term ("tsmc arizona")']


# --- AC-5: refused shapes --------------------------------------------------------------------

@pytest.mark.parametrize("title", [
    "Why Nvidia Is Quietly Rehiring Engineers",
    "TSMC Arizona: Why Apple Quietly Moved Orders",
    "why intel quietly cut 18A",
] + DECEMBER_DL)
def test_the_two_templates_are_refused(title):
    assert tr.template_shape(title) is not None


@pytest.mark.parametrize("title", [
    "TSMC Arizona: Two Years Late and $12B Over",
    "Nvidia Blackwell: The 3% Yield Problem",
    "Sunk Cost Fallacy: Why You Stay in a Job You Hate",
    "What Nvidia Said About Blackwell",  # a "said" without the question that follows
])
def test_other_titles_are_not_a_template(title):
    assert tr.template_shape(title) is None


def test_the_december_titles_are_refused_as_variants():
    for title in DECEMBER_DL:
        term = title.split()[0]
        problems = tr.title_problems(title, term)
        assert any("title template" in p for p in problems), title


# --- AC-5: the same shape as one of the last 10 ----------------------------------------------

RECENT = [(f"Recent Title {i} Here", None) for i in range(9)]


def test_same_shape_as_the_tenth_title_is_refused_the_eleventh_is_not():
    tenth = ("Xeon 6: The Chip Nobody Ordered", "xeon 6")
    title = "TSMC Arizona: The Chip Nobody Wanted"
    assert tr.same_shape_as(title, "tsmc arizona", RECENT + [tenth]) == "Xeon 6: The Chip Nobody Ordered"
    assert tr.same_shape_as(title, "tsmc arizona", RECENT + [("Filler", None), tenth]) is None  # now 11th


def test_shape_ignores_case_and_punctuation_after_the_term():
    recent = [("Intel 18A — THE CHIP, nobody wanted", "intel 18a")]
    assert tr.same_shape_as("TSMC Arizona: the chip NOBODY ordered", "tsmc arizona", recent) is not None
    assert tr.shape("TSMC Arizona: The Chip Apple Wanted", "TSMC Arizona") == ("the", "chip", "apple")


def test_an_old_title_without_a_term_is_compared_whole():
    # A title made before 0024 has no term: its first three words are its shape.
    recent = [("The Chip Nobody Ordered", None)]
    assert tr.same_shape_as("TSMC Arizona: The Chip Nobody Wanted", "tsmc arizona", recent) is not None
    assert tr.same_shape_as("TSMC Arizona: Two Years Late", "tsmc arizona", recent) is None


def test_search_breaks_name_every_problem_and_validate_marks_0024():
    search = ym.Search("nvidia", recent=(("Xeon 6: Why Intel Quietly Won", "xeon 6"),))
    breaks = [str(b) for b in ym.search_breaks(_v("Nvidia: Why Intel Quietly Lost", term="nvidia"), search)]
    assert breaks == [
        'title_variants[0].text: matches the title template "Why ... Quietly ..."',
        'title_variants[0].text: has the same shape as a recent title ("Xeon 6: Why Intel Quietly Won")',
    ]
    v = SimpleNamespace(title="t", metadata_titles=[{"text": "Nvidia Blackwell: The 3% Yield Problem", "keyword": ""}],
                        metadata_description="d", metadata_tags=[], metadata_chapters=None, shorts_title="s",
                        shorts_description="sd", shorts_segment="seg", youtube_video_id=None, localizations=None,
                        search_term="nvidia blackwell")
    result = ym.validate(v)
    assert result["search"] == "0024" and result["hard"] == []
    v.metadata_titles[0]["text"] = "Why the Blackwell Yield Slipped"
    assert ym.validate(v)["status"] == "blocked"  # re-derived from the record at upload, recent window empty


def test_a_video_without_a_term_has_no_search_rules():
    v = SimpleNamespace(metadata_titles=[{"text": "Why Nvidia Is Rehiring"}])
    assert [b for b in ym.hard_breaks(SimpleNamespace(
        title="t", metadata_titles=v.metadata_titles, metadata_description="d", metadata_tags=[],
        metadata_chapters=None, shorts_title="s", shorts_description="sd", shorts_segment="seg",
        youtube_video_id=None, localizations=None)) if "search term" in b.rule] == []
