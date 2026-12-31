"""Spec 0014 — the format rules as code (shared/format_rules.py): ranges, the first 75 words,
the first sentence, the Shorts' first sentence. No Claude request anywhere."""

from pathlib import Path

import pytest

from shared import concepts as C
from shared import format_rules as F

MP = F.load_format("mind_patterns")
DL = F.load_format("delta_ledger")
SUNK = C.find(C.load_concepts("mind_patterns"), "Sunk Cost Fallacy")


def words(n, word="word"):
    return " ".join([word] * n)


def script(opening, rest_words=200):
    return f"{opening} More {words(rest_words)}."


# --- ranges ----------------------------------------------------------------------------------


def test_channel_ranges_are_the_specs():
    assert (MP.words_min, MP.words_max, MP.words_target) == (1100, 1400, 1250)  # spec 0029
    assert (DL.words_min, DL.words_max, DL.words_target) == (1300, 2300, 1800)  # spec 0027
    assert MP.seconds_bounds == (324.0, 528.0)  # 5:24-8:48
    assert DL.seconds_bounds == (486.0, 858.0)  # 8:06-14:18


@pytest.mark.parametrize("fmt, inside, outside", [(MP, (1100, 1400), (1099, 1401)), (DL, (1300, 2300), (1299, 2301))])
def test_length_bounds(fmt, inside, outside):
    assert all(F.length_break(fmt, n) is None for n in inside)
    for n in outside:
        reason = F.length_break(fmt, n)
        assert f"{n} words" in reason and f"{fmt.words_min}-{fmt.words_max}" in reason


def test_range_comes_from_format_yaml(tmp_path):
    """AC-2: a new range is a settings edit, not a code change."""
    folder = tmp_path / "config" / "channels" / "delta_ledger"
    folder.mkdir(parents=True)
    (folder / "format.yaml").write_text("words: [1000, 1200]\nminutes: [6, 8]\ntolerance: 0.1\n", encoding="utf-8")
    fmt = F.load_format("delta_ledger", tmp_path)
    assert F.length_break(fmt, 1100) is None and F.length_break(fmt, 1600) is not None
    assert fmt.seconds_bounds == (324.0, 528.0)


def test_no_file_means_no_rules_and_a_missing_folder_raises(tmp_path):
    (tmp_path / "config" / "channels" / "x").mkdir(parents=True)
    assert F.load_format("x", tmp_path) is None
    with pytest.raises(RuntimeError, match="config/channels"):
        F.load_format("x", tmp_path / "nowhere")


@pytest.mark.parametrize("fmt, inside, outside", [
    (MP, (324, 528), (323, 529)),   # 5:24 / 8:48 pass, 5:23 / 8:49 fail
    (DL, (486, 858), (485, 859)),   # 8:06 / 14:18 pass, 8:05 / 14:19 fail
])
def test_narrated_bounds(fmt, inside, outside):
    assert all(F.narrated_break(fmt, s) is None for s in inside)
    assert F.narrated_break(MP, 323) == "narrated length 5:23 is outside 5:24-8:48"
    # Review I-1: a fractional length shows its tenth, so it never looks inside the range.
    assert F.narrated_break(MP, 528.4) == "narrated length 8:48.4 is outside 5:24-8:48"
    assert F.narrated_break(MP, 528.01) == "narrated length 8:48.1 is outside 5:24-8:48"
    assert F.narrated_break(MP, 323.97) == "narrated length 5:23.9 is outside 5:24-8:48"
    assert all(F.narrated_break(fmt, s) is not None for s in outside)


def test_word_count_is_whitespace_separated():
    assert F.word_count("One two\nthree  four.") == 4
    assert F.word_count(None) == 0


# --- the first 30 seconds (AC-4, AC-5, AC-6) -------------------------------------------------


@pytest.mark.parametrize("phrase", F.LONG_OPENERS)
def test_opener_in_first_75_words_breaks(phrase):
    text = script(f"Sunk cost fallacy keeps you stuck. {phrase.upper()} we look at it.")
    assert any(phrase in b for b in F.opening_breaks(text, list(SUNK.labels)))


def test_opener_after_word_75_passes():
    text = f"Sunk cost fallacy keeps you stuck. More {words(75)} welcome to the end."
    assert F.opening_breaks(text, list(SUNK.labels)) == []


def test_typographic_apostrophe_opener_still_breaks():
    text = script("Sunk cost fallacy keeps you stuck. In today’s video we look at it.")
    assert any("in today's video" in b for b in F.opening_breaks(text, list(SUNK.labels)))


def test_first_sentence_20_vs_21_words():
    twenty = "Sunk cost fallacy " + words(17) + "."
    assert F.word_count(F.first_sentence(script(twenty))) == 20
    assert F.opening_breaks(script(twenty), list(SUNK.labels)) == []
    twenty_one = "Sunk cost fallacy " + words(18) + "."
    assert F.opening_breaks(script(twenty_one), list(SUNK.labels)) == [
        "opening: the first sentence has 21 words, at most 20"]


def test_abbreviations_and_decimals_do_not_end_a_sentence():
    text = "The U.S. Commerce Department said Nvidia sold $1.2 billion of chips to Dr. Smith's lab. Then more."
    assert F.first_sentence(text) == "The U.S. Commerce Department said Nvidia sold $1.2 billion of chips to Dr. Smith's lab."
    assert F.first_sentence("Why? Because you paid.") == "Why?"
    assert F.first_sentence("No end at all") == "No end at all"
    # Review L-1: "no." and the pronoun "I." end a sentence; "No. 1" and an initial do not.
    assert F.first_sentence("The answer is no. Then the market moved anyway.") == "The answer is no."
    assert F.first_sentence("So did I. Then everything changed.") == "So did I."
    assert F.first_sentence("It ranked No. 1 in the survey. Then it fell.") == "It ranked No. 1 in the survey."
    assert F.first_sentence("John F. Kennedy said so. Then more.") == "John F. Kennedy said so."
    assert F.shorts_breaks("The answer is no. Then the market moved anyway.") == []


def test_concept_named_in_opening():
    for opening in ("Sunk cost fallacy keeps you stuck.", "THE SUNK COST FALLACY keeps you stuck.",
                    "You stay. The sunk cost effect is why."):
        assert F.opening_breaks(script(opening), list(SUNK.labels)) == [], opening
    late = f"You stay in a job you hate. More {words(80)} sunk cost fallacy."
    [b] = F.opening_breaks(late, list(SUNK.labels))
    assert "not named in the first 75 words" in b and "Sunk Cost Fallacy" in b


def test_delta_main_actor_named_in_opening():
    assert F.opening_breaks(script("Everyone says Nvidia cannot lose."), ["Nvidia"]) == []
    [b] = F.opening_breaks(script("Everyone says the chip boom cannot end."), ["Nvidia"])
    assert '"Nvidia"' in b
    [b] = F.opening_breaks(script("Everyone says the chip boom cannot end."), [])
    assert "no main actor" in b


# --- the Shorts' first 2 seconds (AC-8) ------------------------------------------------------


def test_shorts_first_sentence_and_fillers():
    assert F.shorts_breaks("You stayed because you already paid. More text here.") == []  # 6 words
    assert F.shorts_breaks("One two three four five six seven eight. More.") == []
    assert F.shorts_breaks("One two three four five six seven eight nine. More.") == [
        "shorts: the first sentence has 9 words, at most 8"]
    for filler in F.SHORTS_FILLERS:
        line = f"{filler.capitalize()} this? It hurts."
        assert any(f'opens with "{filler}"' in b for b in F.shorts_breaks(line)), filler
    assert F.shorts_breaks("“Did you know this?” It hurts.") != []  # a leading quote does not hide it
    assert F.shorts_breaks("Knowing this changes things. More.") == []  # "know" inside a word is not the filler


# --- Spec 0024 (Requirement 6): the strongest number or claim first ---------------------------

@pytest.mark.parametrize("sentence", [
    "TSMC promised 20,000 jobs in Arizona.",  # digits
    "Two-thirds of the promised jobs never came.",  # a ratio word
    "Intel's margin fell by ten percent.",  # percent (and ten)
    "Microsoft says its AI bill will top a billion.",  # billion
    "Nvidia sold $4.2B of chips.",
    # VERIFY round 1 L-2: each word alone carries the number, so dropping it from NUMBER_WORDS fails
    "Margins fell by a percent last year.",  # percent alone
    "Thirds of the promised plants never opened.",  # thirds alone
    "A billion dollars went into a data center.",  # billion alone
])
def test_a_number_counts_in_the_first_sentence(sentence):
    assert F.has_number(sentence)
    assert F.hook_breaks(f"{sentence} More words follow here.", number_first=True) == []


def test_a_first_sentence_without_a_number_is_refused():
    script = "Everyone says Nvidia cannot lose this year. It sold 4 million chips."  # the number is in sentence 2
    assert F.hook_breaks(script, number_first=True) == [
        "opening: the first sentence states no number - lead with the claim's own figure or the one that tests it; "
        "if the material holds none, say the claim came with zero figures"]
    assert F.hook_breaks(script, number_first=False) == []  # Mind Patterns has no number rule


def _words_then(n, name="Sunk Cost Fallacy"):
    return " ".join(["word"] * (n - 1) + [name, "and", "more"])


def test_the_concept_at_word_40_passes_at_word_41_is_refused():
    names = ["Sunk Cost Fallacy", "Sunk Cost Effect"]
    assert F.hook_breaks(_words_then(40), concept_names=names) == []
    assert F.hook_breaks(_words_then(41), concept_names=names) == [
        'opening: the concept ("Sunk Cost Fallacy") is not named within the first 40 words']
    assert F.hook_breaks(_words_then(40, "sunk cost effect"), concept_names=names) == []  # an alias, any case


@pytest.mark.parametrize("opening, label", [
    ("In 2020, TSMC said it would build in Arizona.", "In <year>"),
    ("In the 1990s, Intel owned the fab business.", "In <year>"),
    ("Back in March, Nvidia promised more supply.", "Back in"),
    ("For decades, Intel led chipmaking.", "For decades"),
    ("To understand the sunk cost fallacy, think of a gym.", "To understand"),
    ("Let's start with a simple question about money.", "Let's start with"),
    ("“Back in 2019,” the filing says, nothing was built.", "Back in"),  # behind an opening quote
])
def test_a_background_opening_is_refused_on_both_channels(opening, label):
    for kwargs in ({"number_first": True}, {"concept_names": ["Sunk Cost Fallacy"]}, {}):
        breaks = F.hook_breaks(f"{opening} Sunk Cost Fallacy has 3 parts.", **kwargs)
        assert any(f'"{label} ...' in b for b in breaks), (opening, kwargs, breaks)


def test_background_later_in_the_opening_passes():
    # Plan R-9: checked at the start - "TSMC promised 20,000 jobs. In 2020, ..." passes.
    assert F.hook_breaks("TSMC promised 20,000 jobs. In 2020, it broke ground.", number_first=True) == []
    assert F.hook_breaks("Inside 2020 filings, TSMC promised 20,000 jobs.", number_first=True) == []


def test_spec_0014_opening_checks_still_refuse_what_they_refused():
    # AC-8: the 0014 opening rules are unchanged.
    assert F.opening_breaks("Welcome back. Sunk cost fallacy keeps you stuck.", ["Sunk Cost Fallacy"]) == [
        'opening: "welcome" in the first 75 words']
    long_first = " ".join(["word"] * 21) + ". Sunk Cost Fallacy."
    assert F.opening_breaks(long_first, ["Sunk Cost Fallacy"]) == ["opening: the first sentence has 21 words, at most 20"]
