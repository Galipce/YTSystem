"""Spec 0023 — the thumbnail concept rules (AC-1) and the honesty check (AC-3)."""

import pytest

from shared.thumbnail_concept import concept_refusal, honesty_problems, numbers_in

STYLES = ("symbolic-figure", "symbolic-object", "symbolic-scene")


def concept(**over):
    base = {"focal_subject": "an hourglass with sand flowing up", "hook": "Time LIES",
            "accent_word": "LIES", "style": "symbolic-object"}
    base.update(over)
    return base


def test_a_usable_concept_passes():
    assert concept_refusal(concept(), "Why Stress Bends Your Sense of Time", STYLES) is None


@pytest.mark.parametrize(
    "bad,why",
    [
        (None, "no thumbnail concept"),
        ("a string", "no thumbnail concept"),
        ({"hook": "x"}, "no thumbnail concept"),
        (concept(focal_subject=" "), "no focal subject"),
        (concept(hook=""), "hook is empty"),
        (concept(hook="Your Clock Is LYING", accent_word="LYING"), "4 words"),
        (concept(accent_word="TRUTH"), "not in the hook"),
        (concept(accent_word="Time LIES"), "exactly one word"),
        (concept(style="photo-of-a-ceo"), "not one of the channel's styles"),
    ],
)
def test_unusable_concepts_are_refused(bad, why):
    reason = concept_refusal(bad, "Why Stress Bends Your Sense of Time", STYLES)
    assert reason is not None and why in reason


def test_boundaries_three_words_and_one_shared_title_word():
    # Verify: AC-1 boundaries - exactly 3 words pass; one shared content word passes, two fail.
    title = "The Sunk Cost Trap in Your Career"
    assert concept_refusal(concept(hook="Quit ALREADY Now", accent_word="ALREADY"), title, STYLES) is None
    assert concept_refusal(concept(hook="Career TRAP", accent_word="TRAP"), title, STYLES) is not None
    assert concept_refusal(concept(hook="Career EXIT", accent_word="EXIT"), title, STYLES) is None
    assert "repeats the title" in concept_refusal(concept(hook="Sunk CAREER", accent_word="CAREER"), title, STYLES)


def test_articles_and_prepositions_do_not_count_as_shared():
    title = "The Cost of Waiting in Line"
    # "the", "of", "in" are shared but not counted; "cost" is the one shared content word
    assert concept_refusal(concept(hook="The COST of", accent_word="COST"), title, STYLES) is None


def test_accent_and_hook_match_ignore_case_and_punctuation():
    assert concept_refusal(concept(hook="Time... LIES!", accent_word="lies"), "Stress and the Clock", STYLES) is None


def test_numbers_found_on_a_variant():
    assert numbers_in("$4B GONE") == ["$4B"]
    assert numbers_in("73% QUIT in 2008") == ["73%", "2008"]
    assert numbers_in("No numbers here") == []


def test_every_number_and_name_must_be_verbatim_in_the_script():
    script = "Qualcomm lost $4B of orders in 2025. Apple builds its own modem now; 73% of the chips moved."
    assert honesty_problems(["$4B GONE"], ["Qualcomm", "Apple"], script) == []
    problems = honesty_problems(["$5B GONE", "73% LEFT"], ["Qualcomm", "Samsung"], script)
    assert problems == ["number '$5B' is not in the script", "name 'Samsung' is not in the script"]


def test_a_number_inside_a_longer_number_does_not_count():
    # "4" on the thumbnail is not proven by "$4B" or "2024" in the script
    assert honesty_problems(["4 REASONS"], [], "They lost $4B in 2024.") == ["number '4' is not in the script"]
    assert honesty_problems(["4 REASONS"], [], "There are 4 reasons.") == []
