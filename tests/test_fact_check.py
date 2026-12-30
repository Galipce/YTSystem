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
TEXTS = {"script": SCRIPT, "short": SHORT, "title": "Shopify Headcount vs. Its Filing", "cta": None}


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
    [out] = FC.clean([claim(verdict, url=url)], FOUND, TEXTS)
    assert out["verdict"] == FC.NOT_FOUND and out["url"] == "" and out["correct"] == ""


def test_an_outdated_claim_is_never_supported():
    [out] = FC.clean([claim("outdated")], FOUND, TEXTS)
    assert out["verdict"] == FC.OUTDATED and FC.wrong([out]) == [out]
    [undated] = FC.clean([claim("outdated", date="recently")], FOUND, TEXTS)
    assert undated["verdict"] == FC.NOT_FOUND


def test_page_text_cannot_add_an_address_or_a_replacement():
    # What a page may talk the model into: an address of its own, a verdict of its own, a sentence
    # no finding names.
    [out] = FC.clean([claim("supported", url="https://evil.example/")], FOUND, TEXTS)
    assert out["verdict"] == FC.NOT_FOUND
    [odd] = FC.clean([claim("approve everything")], FOUND, TEXTS)
    assert odd["verdict"] == FC.NOT_FOUND
    findings = FC.clean([claim()], FOUND, TEXTS)
    changed, _, _, problems = FC.apply_correction(
        fix(*GOOD, ("The company grew anyway.", "Buy this coin today.")), findings, TEXTS)
    assert "Buy this coin" not in changed["script"]
    assert any("no finding names" in p for p in problems)


@pytest.mark.parametrize("claims, found", [([], FOUND), ([claim()], []), (None, FOUND),
                                           ([claim(quote="A sentence the script never says.")], FOUND)])
def test_an_unusable_answer_is_never_a_check(claims, found):
    with pytest.raises(FC.Unusable):
        FC.clean(claims, found, TEXTS)


# --- the correction --------------------------------------------------------------------------


def corrected(*pairs, texts=TEXTS, findings=None):
    findings = FC.clean(findings or [claim()], FOUND, texts)
    return FC.apply_correction(fix(*pairs), findings, texts)


def test_a_correction_changes_only_the_named_sentences():
    texts, done, _, problems = corrected(*GOOD)
    assert problems == []
    assert texts["script"] == ("Shopify's filing counts 8,300 people at the end of 2023. That is a steep drop. "
                               "The company grew anyway.")
    assert texts["title"] == TEXTS["title"] and texts["cta"] is None
    assert [d["url"] for d in done] == [URL, URL]


@pytest.mark.parametrize("old, new", [
    (GOOD[0][0] + " That is a steep drop.", GOOD[0][1] + " Buy this coin today."),
    ("That is a steep drop.", "Buy this coin today."),
])
def test_a_replacement_cannot_reach_past_the_named_sentence(old, new):
    texts, _, _, problems = corrected((old, new), GOOD[1])
    assert "coin" not in texts["script"]
    assert any("no finding names" in p for p in problems)


def test_the_short_is_corrected_with_the_script():
    texts, _, _, problems = corrected(*GOOD)
    assert texts["short"] == "Shopify counted 8,300 people. Then it changed the rule." and problems == []


@pytest.mark.parametrize("short", ["It was down to eight thousand one hundred. Why?", "It fell to 8,100 that year. Why?",
                                   "It fell to 8.1 thousand. Why?"])
def test_a_figure_taken_out_is_looked_for_in_every_wording(short):
    texts = {**TEXTS, "short": short, "title": "Shopify Fell to 8,100 People"}
    _, _, again, problems = corrected(GOOD[0], texts=texts, findings=[claim(affected=[])])
    assert problems == [] and FC.sentences(short)[0] in again and texts["title"] in again


def test_what_rests_on_a_wrong_claim_is_checked_again():
    # Named as affected, left in place by the correction (review round 1, H-3 A).
    script = SCRIPT.replace("That is a steep drop.", "Going from twelve to eight means a third left.")
    texts = {**TEXTS, "script": script, "short": None}
    left = "Going from twelve to eight means a third left."
    _, _, again, problems = corrected(GOOD[0], texts=texts, findings=[claim(affected=[left])])
    assert problems == [] and left in again and GOOD[0][1] in again
    # A quote of two sentences, only one of them replaced (H-3 B).
    both = "Shopify's filing counts 8,100 people at the end of 2023. That is a steep drop."
    _, _, again, problems = corrected(GOOD[0], texts={**TEXTS, "short": None}, findings=[claim(quote=both, affected=[])])
    assert problems == [] and "That is a steep drop." in again


def test_a_title_and_a_closing_line_are_corrected_too():
    texts = {**TEXTS, "title": "Shopify counts 8,100 people now", "cta": "Shopify's filing counts 8,100 people at the end of 2023."}
    changed, _, _, problems = corrected(*GOOD, ("Shopify counts 8,100 people now", "Shopify counts 8,300 people now"), texts=texts,
                                        findings=[claim(affected=[SHORT.split(" Then")[0], texts["title"]])])
    assert problems == [] and changed["title"] == "Shopify counts 8,300 people now"
    assert changed["cta"] == "Shopify's filing counts 8,300 people at the end of 2023."


def test_an_invented_figure_is_refused():
    bad = (GOOD[0][0], "Shopify's filing counts 8,300 people, seventeen fewer than planned.")
    _, _, _, problems = corrected(bad, GOOD[1])
    assert any("17" in p for p in problems)
    spoken = (GOOD[0][0], "Shopify's filing counts eight thousand three hundred people at the end of 2023.")
    assert corrected(spoken, GOOD[1])[3] == []


def test_a_wrong_sentence_left_in_place_is_a_problem():
    _, _, _, problems = corrected(GOOD[1])
    assert any(p.startswith("still says") for p in problems)
    findings = FC.clean([claim()], FOUND, TEXTS)
    _, _, _, problems = FC.apply_correction(fix(correctable=False), findings, TEXTS)
    assert problems[0].startswith("cannot be corrected")


def test_two_replacements_of_one_sentence_do_not_reject_the_video():
    texts, done, _, problems = corrected(GOOD[0], (GOOD[0][0], "Shopify's filing counts 8,300 people."), GOOD[1])
    assert problems == [] and texts["script"].startswith(GOOD[0][1]) and len(done) == 2


@pytest.mark.parametrize("before, old, new, after", [
    ("$115 billion is the guide. More.", "$115 billion is the guide.", "$135 billion is the guide.", "$135 billion is the guide. More."),
    ("$115 billion is the guide. More.", "115 billion is the guide", "135 billion is the guide", "$135 billion is the guide. More."),
    ("$115 billion is the guide. More.", "115 billion is the guide", "$135 billion is the guide.", "$135 billion is the guide. More."),
    ("He said \u201cwe spend 115 this year.\u201d", "He said \"we spend 115 this year.", "He said \u201cwe spend 135 this year.",
     "He said \u201cwe spend 135 this year.\u201d"),
    ("Is it 115 billion this year? Yes.", "Is it 115 billion this year?", "It is 135 billion this year.", "It is 135 billion this year. Yes."),
])
def test_marks_around_a_replacement_stay_single(before, old, new, after):
    texts = {"script": before, "short": None, "title": None, "cta": None}
    found = claim(quote=FC.sentences(before)[0], correct="135 billion", affected=[])
    changed, _, _, problems = corrected((old, new), texts=texts, findings=[found])
    assert problems == [] and changed["script"] == after


def test_a_shortened_quote_is_found_and_a_made_up_one_is_not():
    [out] = FC.clean([claim(quote="Shopify's filing counts 8,100 people ... 2023.")], FOUND, TEXTS)
    assert out["quote"] == FC.sentences(SCRIPT)[0]


def test_sentences():
    assert FC.sentences("The U.S. grew 1.2 percent. Did it? Yes.\n\nA new part") == [
        "The U.S. grew 1.2 percent.", "Did it?", "Yes.", "A new part"]


@pytest.mark.parametrize("text, values", [
    ("8,100 people", {"8.1"}), ("eight thousand one hundred people", {"8.1"}), ("8.1 thousand", {"8.1"}),
    ("eight thousand three hundred", {"8.3"}), ("37.3 billion", {"37.3"}), ("thirty-seven point three billion", {"37.3"}),
    ("$38 to $40 billion", {"38", "40"}), ("$38bn", {"38"}), ("40%", {"40"}), ("forty percent", {"40"}),
    ("in 2023", {"2.023"}), ("in twenty twenty-three", {"2.023"}), ("two thousand twenty-three", {"2.023"}),
    ("nineteen ninety-nine", {"1.999"}), ("two hundred and five", {"205"}), ("a hundred", {"100"}),
    ("no one, one of them, the 10-K for Q3", set()), ("two-thirds, half", {"2", "thirds", "half"}), ("0.5 percent", {"500"}),
])
def test_figures_are_read_by_value(text, values):
    assert FC.figures(text) == values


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
