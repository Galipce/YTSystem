"""A retry must not re-split the script, or it re-buys the whole narration.

The audio cache is keyed on the exact line - voice id plus text, see
_synthesize_cached - so a re-run that moves a single scene boundary
misses every cached file. On 2026-09-02 that turned a retry meant to cost
nothing into a hard stop: the ElevenLabs account was at 0 credits, the
job died on TTSQuotaExceeded, and a video whose audio was already sitting
complete on disk could not be rebuilt at all.

The retry in question was re-sourcing stock now that the vision relevance
check works - a reason with nothing to do with how the script is split.
"""

from services.asset_gen.generator import _breakdown_prompt, _prior_narration

SCRIPT = "One. Two. Three."
SHORTS = "One."
MANIFEST = {
    "scenes": [
        {"narration": "One.", "audio": "scene_0.mp3"},
        {"narration": "Two.", "audio": "scene_1.mp3"},
        {"narration": "Three.", "audio": "scene_2.mp3"},
    ]
}


def test_prior_slices_are_read_from_the_manifest():
    assert _prior_narration(MANIFEST) == ["One.", "Two.", "Three."]


def test_a_first_run_has_no_prior_slices():
    assert _prior_narration({}) == []
    assert _prior_narration(None) == []


def test_scenes_without_narration_are_ignored():
    assert _prior_narration({"scenes": [{"audio": "a.mp3"}, {"narration": "Kept."}]}) == ["Kept."]


def test_a_first_run_prompt_is_unchanged():
    """No prior split means the original prompt, byte for byte - this must
    not change how a normal first pass behaves."""
    assert _breakdown_prompt(SCRIPT, SHORTS, []) == (
        f"## Script\n\n{SCRIPT}\n\n## Shorts segment\n\n{SHORTS}"
    )


def test_a_retry_pins_every_prior_line():
    prompt = _breakdown_prompt(SCRIPT, SHORTS, _prior_narration(MANIFEST))

    assert prompt.startswith(f"## Script\n\n{SCRIPT}")
    for n, line in enumerate(["One.", "Two.", "Three."], start=1):
        assert f"{n}. {line}" in prompt


def test_the_instruction_forbids_the_edits_that_break_the_cache():
    prompt = _breakdown_prompt(SCRIPT, SHORTS, ["One.", "Two."])

    lowered = prompt.lower()
    assert "exactly" in lowered
    assert "character-for-character" in lowered
    for edit in ("merge", "split", "reword", "reorder"):
        assert edit in lowered


def test_fresh_visuals_are_still_requested():
    """Pinning the words is the point; pinning the pictures would defeat
    the retry, which exists to re-source them."""
    prompt = _breakdown_prompt(SCRIPT, SHORTS, ["One."])

    assert "image_prompt" in prompt
    assert "stock_search_query" in prompt
