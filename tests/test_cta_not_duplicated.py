"""The closing line was being spoken twice, back to back.

script_gen writes the closing beat into `cta_line` and also, often,
ends the script with that same sentence. asset_gen then appended a CTA
scene carrying `cta_line` over the final scene's own visual - so the
viewer heard the line, then heard it again over the same picture.

Found 2026-09-17 from a viewer comment on a published video
(NjQZRC07TQA): "What that inventory number says on the next call - I'll
be watching." is scene 22 and scene 23. 55 of the 100 videos in the
database carried it and 15 were already live on the channels.

This is the shape of defect the inauthentic-content policy is about
(CLAUDE.md section 2) as much as it is a quality one - a video that
repeats its own last sentence reads as unedited output.
"""

import inspect

from services.asset_gen.generator import _already_closes_with, run_asset_gen


CTA = "What that inventory number says on the next call - I'll be watching."


def test_the_exact_line_is_recognised():
    assert _already_closes_with({"narration": CTA}, CTA)


def test_whitespace_differences_do_not_hide_it():
    """The script and the cta_line field come from one model call but not
    one string - line breaks and double spaces differ between them, and a
    naive equality check misses every real case."""
    noisy = "What that inventory  number says on the next call -\n I'll be watching."

    assert _already_closes_with({"narration": noisy}, CTA)


def test_a_lead_in_sentence_before_the_line_still_counts():
    """The closing scene often carries one sentence of lead-in and then
    the same final line."""
    spoken = "The warehouses tell a different story. " + CTA

    assert _already_closes_with({"narration": spoken}, CTA)


def test_a_different_closing_line_is_left_alone():
    """The CTA scene exists for a reason - when the script does not end
    on it, it must still be added."""
    assert not _already_closes_with({"narration": "That is the whole story."}, CTA)


def test_the_line_appearing_earlier_does_not_count():
    """Only the end matters. A line echoed mid-scene and then followed by
    a real closing sentence is not a duplicate."""
    spoken = CTA + " But the filings say otherwise."

    assert not _already_closes_with({"narration": spoken}, CTA)


def test_an_empty_cta_never_matches():
    assert not _already_closes_with({"narration": "anything"}, "")
    assert not _already_closes_with({"narration": "anything"}, None)


def test_a_scene_with_no_narration_does_not_crash():
    assert not _already_closes_with({}, CTA)


def test_the_guard_runs_before_the_cta_scene_is_appended():
    source = inspect.getsource(run_asset_gen)

    guard = source.index("_already_closes_with(scene_manifest[-1], cta_line)")
    append = source.index("scene_manifest.append(cta_scene)")

    assert guard < append, "the check has to come before the append"


# ── the breakdown repeats the line on its own ─────────────────────────────

def test_a_repeated_tail_is_collapsed_to_one():
    """The CTA guard was not enough. The breakdown emits the closing line
    several times by itself: on 5444f041 the same 91-character line came
    back as four consecutive scenes, and one video repeats it eight
    times."""
    from services.asset_gen.generator import _collapse_repeated_tail

    scenes = [{"narration": "body"}] + [{"narration": CTA} for _ in range(4)]

    removed = _collapse_repeated_tail(scenes)

    assert removed == 3
    assert [s["narration"] for s in scenes] == ["body", CTA]


def test_whitespace_differences_are_still_the_same_line():
    from services.asset_gen.generator import _collapse_repeated_tail

    scenes = [{"narration": "body"}, {"narration": CTA}, {"narration": CTA.replace(" ", "  ")}]

    assert _collapse_repeated_tail(scenes) == 1


def test_a_normal_ending_is_untouched():
    from services.asset_gen.generator import _collapse_repeated_tail

    scenes = [{"narration": "one"}, {"narration": "two"}, {"narration": "three"}]

    assert _collapse_repeated_tail(scenes) == 0
    assert len(scenes) == 3


def test_a_single_scene_video_is_safe():
    from services.asset_gen.generator import _collapse_repeated_tail

    scenes = [{"narration": "only"}]

    assert _collapse_repeated_tail(scenes) == 0
    assert len(scenes) == 1


def test_empty_narrations_are_not_treated_as_repeats():
    """Two scenes with no narration are not the same line said twice."""
    from services.asset_gen.generator import _collapse_repeated_tail

    scenes = [{"narration": "body"}, {"narration": ""}, {"narration": ""}]

    assert _collapse_repeated_tail(scenes) == 0


def test_the_collapse_runs_before_the_manifest_is_written():
    """A repeat that reaches the manifest reaches the render."""
    source = inspect.getsource(run_asset_gen)

    collapse = source.index("_collapse_repeated_tail(scene_manifest)")
    write = source.index('"scenes": scene_manifest')

    assert collapse < write
