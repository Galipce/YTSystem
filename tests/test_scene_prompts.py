"""Spec 0032, R-10: the script prompts gained a section and lost nothing; the drawing prompts name the machine-made look."""

from pathlib import Path

import pytest

PROMPTS = Path(__file__).resolve().parents[1] / "prompts"


@pytest.mark.parametrize("before, after", [("delta_ledger_v7", "delta_ledger_v8"), ("mind_patterns_v6", "mind_patterns_v7")])
def test_the_script_prompt_only_gained_the_scene_section(before, after):
    old = (PROMPTS / "script_gen" / f"{before}.md").read_text(encoding="utf-8").splitlines()
    new = (PROMPTS / "script_gen" / f"{after}.md").read_text(encoding="utf-8")
    start, end = new.index("## Scenes the viewer can see"), new.index("## Output\n")
    assert start < end and "One exact detail beats three adjectives" in new[start:end]
    assert (new[:start] + new[end:]).splitlines()[1:] == old[1:]


def test_delta_ledger_scenes_stay_sourced():
    text = (PROMPTS / "script_gen" / "delta_ledger_v8.md").read_text(encoding="utf-8")
    assert "The detail comes from the source, never from you." in text and "Never work out a new figure" in text


def test_the_drawing_prompts_name_the_machine_made_look():
    for name in ("scene_v1.md", "look_v1.md"):
        text = (PROMPTS / "scene_code" / name).read_text(encoding="utf-8")
        assert "glass panels" in text and "glow" in text and "floating icons" in text
