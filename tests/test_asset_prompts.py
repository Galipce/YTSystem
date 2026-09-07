"""Prompt selection is what decides how a channel's video looks, and it
used to be wrong in two ways at once.

The scene prompt was resolved as a hardcoded `{slug}_v1.md`, so CLAUDE.md
section 8's "prompts are versioned, not edited in place" could not be
followed without also editing Python. And the stock relevance check was a
single shared file that told the model it was judging "a
psychology-explainer video" - including when it was judging Delta
Ledger's business/tech stock.

Between them, one finished Mind Patterns video shipped carrying six
visual languages: a black-and-white stock photo, a catalogue shot of a
radiator, a cinematic photograph, a frame with someone else's caption
burned into it, a children's-book nursery illustration, and a neon
labelled brain diagram.
"""

import pytest

from services.asset_gen.generator import (
    _prompt_path,
    _relevance_system_prompt,
    _system_prompt,
)


def _flat(text: str) -> str:
    """Prompts are hand-wrapped prose, so a phrase a test cares about is
    routinely split across a line break and an indent."""
    return " ".join(text.lower().split())


def _write(directory, name, body="# prompt\n"):
    path = directory / name
    path.write_text(body, encoding="utf-8")
    return path


@pytest.fixture
def prompts(tmp_path, monkeypatch):
    directory = tmp_path / "prompts" / "asset_gen"
    directory.mkdir(parents=True)
    monkeypatch.setattr("services.asset_gen.generator.ROOT", tmp_path)
    return directory


def test_newest_version_wins(prompts):
    _write(prompts, "mind_patterns_v1.md")
    newest = _write(prompts, "mind_patterns_v2.md")

    assert _prompt_path("mind_patterns") == newest


def test_versions_sort_numerically_not_lexically(prompts):
    """v10 beats v9 - a plain sort would pick v9 and quietly serve a
    prompt two versions stale."""
    _write(prompts, "mind_patterns_v9.md")
    newest = _write(prompts, "mind_patterns_v10.md")

    assert _prompt_path("mind_patterns") == newest


def test_a_channel_without_a_prompt_is_an_error_not_a_silent_default(prompts):
    _write(prompts, "mind_patterns_v1.md")

    with pytest.raises(FileNotFoundError):
        _prompt_path("some_other_channel")


def test_relevance_prompt_is_per_channel(prompts):
    _write(prompts, "mind_patterns_relevance_v1.md", "MIND BAR\n")
    _write(prompts, "delta_ledger_relevance_v1.md", "DELTA BAR\n")

    assert "MIND BAR" in _relevance_system_prompt("mind_patterns")
    assert "DELTA BAR" in _relevance_system_prompt("delta_ledger")


def test_relevance_falls_back_to_the_shared_file(prompts, tmp_path, monkeypatch):
    """A new channel must not crash asset_gen before it has its own bar."""
    shared = tmp_path / "shared_relevance.md"
    shared.write_text("SHARED BAR\n", encoding="utf-8")
    monkeypatch.setattr("services.asset_gen.generator.RELEVANCE_PROMPT_PATH", shared)

    assert "SHARED BAR" in _relevance_system_prompt("brand_new_channel")


def test_scene_and_relevance_prompts_do_not_collide(prompts):
    """`mind_patterns_v*.md` must not match `mind_patterns_relevance_v*.md`
    - if it did, the relevance bar could be served as the scene prompt."""
    scene = _write(prompts, "mind_patterns_v1.md", "SCENE\n")
    _write(prompts, "mind_patterns_relevance_v1.md", "RELEVANCE\n")

    assert _prompt_path("mind_patterns") == scene
    assert "SCENE" in _system_prompt("mind_patterns")


# ── the shipped prompts themselves ────────────────────────────────────────

def test_mind_patterns_asks_for_photography_not_illustration():
    body = _system_prompt("mind_patterns").lower()

    assert "documentary photograph" in body
    assert "storybook" in body, "the observed failure mode must be named"
    assert "psych2go" not in body, "the flat-illustration direction is gone"


def test_every_channel_bans_burned_in_text_and_neon_brains():
    """Both were shipped, in the same video, on a channel whose own
    prompt already said no on-image text."""
    for slug in ("mind_patterns", "delta_ledger"):
        bar = _relevance_system_prompt(slug).lower()
        assert "watermark" in bar
        assert "digital brain" in bar


def test_delta_keeps_charts_and_is_not_told_it_is_psychology():
    bar = _relevance_system_prompt("delta_ledger").lower()

    assert "chart" in bar, "charts are this channel's evidence device"
    assert "psychology explainer" not in bar
    assert "an investigative" in bar


def test_mind_patterns_bar_does_not_whitelist_vector_graphics():
    """v1 called flat vector/icon graphics "a good stylistic fit for this
    channel" and declared style mismatch never a failure reason - the two
    lines that let the mixed-medium cut through."""
    bar = _relevance_system_prompt("mind_patterns").lower()

    assert "not a failure reason" not in bar
    assert "good stylistic fit" not in bar


def test_text_ban_is_about_subject_choice_not_just_wording():
    """Stating "no text in the image" was not enough: probed against a
    real script, the model still asked for a sticky note "that reads
    'No habit without consent'". The ban has to name the subjects that
    exist to carry words, or it gets written around."""
    body = _system_prompt("mind_patterns").lower()

    for surface in ("sticky note", "whiteboard", "sign", "a hand writing"):
        assert surface in body, f"{surface} is not named as off-limits"


def test_delta_queries_name_filmable_scenes_not_companies():
    """Stock libraries hold no footage of Meta, Nvidia or TSMC, and this
    channel's narration is almost always about one of them. Measured
    2026-09-02: with company-shaped queries, 11 of 18 scenes in one
    finished video fell through to AI generation and the video was
    blocked at ai_visual_ratio 0.58 against the 0.50 ceiling - by the
    gate that exists to keep real footage in the mix."""
    body = _flat(_system_prompt("delta_ledger"))

    assert "server room" in body, "the query examples must be things stock actually has"
    assert "avoid company names" in body
    assert "physical scene the claim lives in" in body


def test_delta_bar_accepts_the_industry_setting_for_a_named_company():
    """The calibration that follows from the above: a real server hall
    for a data-centre spending claim is a match, even though it is not
    that company's server hall."""
    bar = _flat(_relevance_system_prompt("delta_ledger"))

    assert "the named company is never the test" in bar
    assert "server hall" in bar


def test_delta_bar_still_rejects_business_cliche():
    """Loosening toward the industry setting must not become an amnesty
    for staged filler that fits any narration at all."""
    bar = _flat(_relevance_system_prompt("delta_ledger"))

    assert "handshakes" in bar
    assert "fits any narration" in bar


def test_mind_patterns_accepts_a_comparable_human_moment():
    """Same calibration Delta needed, for the same reason: no stock
    library holds the exact moment the narration describes, and judging
    against it fails almost everything - which pushes the video onto AI
    images or repeated stills, the two things the other gates catch."""
    bar = _flat(_relevance_system_prompt("mind_patterns"))

    assert "the exact scenario is never the test" in bar
    assert "a real person in a situation of the same kind" in bar


def test_mind_patterns_still_rejects_staged_filler():
    bar = _flat(_relevance_system_prompt("mind_patterns"))

    assert "fit any narration at all" in bar
    assert "watermark" in bar
