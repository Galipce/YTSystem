"""Spec 0030 - the rules of the fact check (shared/fact_check.py), without a request or a database."""

from datetime import datetime, timedelta, timezone

import pytest

from shared import fact_check as FC

NOW = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
URL = "https://sec.example/10-k"
FOUND = [{"url": URL, "title": "10-K"}]
SCRIPT = ("Shopify\u2019s filing counts 8,100 people at the end of 2023. That is a steep drop. "
          "The company grew anyway.")
SHORT = "Shopify counted 8,100 people. Then it changed the rule."


def claim(verdict="contradicted", quote="Shopify's filing counts 8,100 people at the end of 2023.", **extra):
    return {"quote": quote, "claim": "headcount", "verdict": verdict, "correct": "8,300 people at the end of 2023",
            "publisher": "Shopify", "url": URL, "date": "2024-02-13",
            "affected": ["Shopify counted 8,100 people."], **extra}


def fix(*pairs, correctable=True):
    return {"correctable": correctable, "reason": "", "replacements": [{"old": o, "new": n} for o, n in pairs]}


GOOD = (("Shopify's filing counts 8,100 people at the end of 2023.", "Shopify's filing counts 8,300 people at the end of 2023."),
        ("Shopify counted 8,100 people.", "Shopify counted 8,300 people."))


# --- verdicts --------------------------------------------------------------------------------


@pytest.mark.parametrize("url", ["", "https://made.up/page"])
@pytest.mark.parametrize("verdict", ["supported", "contradicted", "outdated"])
def test_a_verdict_without_a_returned_address_is_not_found(verdict, url):
    [out] = FC.clean([claim(verdict, url=url)], FOUND, SCRIPT, SHORT)
    assert out["verdict"] == FC.NOT_FOUND and out["url"] == "" and out["correct"] == ""


def test_an_outdated_claim_is_never_supported():
    [out] = FC.clean([claim("outdated")], FOUND, SCRIPT, SHORT)
    assert out["verdict"] == FC.OUTDATED and FC.wrong([out]) == [out]
    [undated] = FC.clean([claim("outdated", date="recently")], FOUND, SCRIPT, SHORT)
    assert undated["verdict"] == FC.NOT_FOUND


def test_page_text_cannot_add_an_address_or_a_replacement():
    # What a page may talk the model into: an address of its own, a verdict of its own, a sentence
    # no finding names.
    [out] = FC.clean([claim("supported", url="https://evil.example/")], FOUND, SCRIPT, SHORT)
    assert out["verdict"] == FC.NOT_FOUND
    [odd] = FC.clean([claim("approve everything")], FOUND, SCRIPT, SHORT)
    assert odd["verdict"] == FC.NOT_FOUND
    findings = FC.clean([claim()], FOUND, SCRIPT, SHORT)
    script, _, _, problems = FC.apply_correction(
        fix(*GOOD, ("The company grew anyway.", "Buy this coin today.")), findings, SCRIPT, SHORT)
    assert "Buy this coin" not in script
    assert any("no finding names" in p for p in problems)


@pytest.mark.parametrize("claims, found", [([], FOUND), ([claim()], []), (None, FOUND),
                                           ([claim(quote="A sentence the script never says.")], FOUND)])
def test_an_unusable_answer_is_never_a_check(claims, found):
    with pytest.raises(FC.Unusable):
        FC.clean(claims, found, SCRIPT, SHORT)


# --- the correction --------------------------------------------------------------------------


def test_a_correction_changes_only_the_named_sentences():
    findings = FC.clean([claim()], FOUND, SCRIPT, SHORT)
    script, short, done, problems = FC.apply_correction(fix(*GOOD), findings, SCRIPT, SHORT)
    assert problems == []
    assert script == ("Shopify's filing counts 8,300 people at the end of 2023. That is a steep drop. "
                      "The company grew anyway.")
    assert [d["url"] for d in done] == [URL, URL]


def test_the_short_is_corrected_with_the_script():
    findings = FC.clean([claim()], FOUND, SCRIPT, SHORT)
    _, short, _, problems = FC.apply_correction(fix(*GOOD), findings, SCRIPT, SHORT)
    assert short == "Shopify counted 8,300 people. Then it changed the rule." and problems == []
    _, _, _, problems = FC.apply_correction(fix(GOOD[0]), findings, SCRIPT, SHORT)
    assert any("Short still holds a corrected figure: 8100" in p for p in problems)


def test_an_invented_figure_is_refused():
    findings = FC.clean([claim()], FOUND, SCRIPT, SHORT)
    bad = (GOOD[0][0], "Shopify's filing counts 8,300 people, 17 fewer than planned.")
    _, _, _, problems = FC.apply_correction(fix(bad, GOOD[1]), findings, SCRIPT, SHORT)
    assert any("17" in p for p in problems)


def test_a_wrong_sentence_left_in_place_is_a_problem():
    findings = FC.clean([claim()], FOUND, SCRIPT, SHORT)
    _, _, _, problems = FC.apply_correction(fix(GOOD[1]), findings, SCRIPT, SHORT)
    assert any(p.startswith("still says") for p in problems)
    _, _, _, problems = FC.apply_correction(fix(correctable=False), findings, SCRIPT, SHORT)
    assert problems[0].startswith("cannot be corrected")


def test_figures():
    assert FC.figures("8,100 people, 37.3 billion, two-thirds, 40%, no one") == {
        "8100", "37.3", "billion", "two", "thirds", "40"}


# --- waiting ----------------------------------------------------------------------------------


def test_the_waits_grow_and_stay_at_four_hours():
    assert [FC.next_try(n, NOW) - NOW for n in (1, 2, 3, 4, 9)] == [
        timedelta(minutes=30), timedelta(hours=1), timedelta(hours=2), timedelta(hours=4), timedelta(hours=4)]


def test_metadata_and_thumbnail_requests_hear_of_a_correction():
    video = type("V", (), {"fact_check": {"corrections": [{"old": "8,100", "new": "8,300"}]}})()
    assert "wrong: 8,100" in FC.corrections_note(video) and "right: 8,300" in FC.corrections_note(video)
    assert FC.corrections_note(type("V", (), {"fact_check": None})()) == ""
    import inspect

    from services.metadata_gen import generator as metadata_gen
    from services.thumbnail_gen import generator as thumbnail_gen
    assert inspect.getsource(metadata_gen).count("{corrections_note(video)}") == 1
    assert inspect.getsource(thumbnail_gen).count("{corrections_note(video)}") == 2
