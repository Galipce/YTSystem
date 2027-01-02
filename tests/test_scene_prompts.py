"""Spec 0032, R-10: the script prompts gained a section and lost nothing; the drawing prompts name the machine-made look."""

from pathlib import Path

import pytest
from PIL import ImageFont

ROOT = Path(__file__).resolve().parents[1]
PROMPTS = ROOT / "prompts"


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
    for name in ("scene_v2.md", "look_v1.md"):
        text = (PROMPTS / "scene_code" / name).read_text(encoding="utf-8")
        assert "glass panels" in text and "glow" in text and "floating icons" in text


@pytest.mark.parametrize("font", ["ArchivoBlack-Regular", "AlfaSlabOne-Regular", "DejaVuSansMono-Bold"])
@pytest.mark.parametrize("text", ["PROGRESS", "temporary", "capital spending", "26", "markets", "Commitments", "WAREHOUSE",
                                  "MONTHLY", "$47", "2 a week", "10,000", "3.5%", "3½%", "WOMAN", "women", "W", "Q&A", "+12%"])
def test_the_widths_given_to_the_writer_fit_the_real_typeface(font, text):
    prompt = (PROMPTS / "scene_code" / "scene_v2.md").read_text(encoding="utf-8")
    assert '0.82 for a capital, 0.66 for a small letter, 0.68 for a digit or "$", 1.05 for M, W, m, w\n' in prompt
    assert "a sign such as % ½ & +, 0.35 for a space, point, comma or hyphen" in prompt
    assert "20 % wider than the text" in prompt
    told = sum(1.05 if c in "MWmw%½&+" else 0.35 if c in " .,-" else 0.68 if c in "0123456789$" else 0.82 if c.isupper()
               else 0.66 for c in text)
    # DejaVu Sans Mono comes from the system package, not from assets: every letter is 1233 of 2048 units wide.
    mono = font.startswith("DejaVu")
    real = (len(text) * 1233 / 2048 if mono
            else ImageFont.truetype(ROOT / "assets" / "fonts" / f"{font}.ttf", 100).getlength(text) / 100)
    assert real <= told * 1.2, "a frame of the told width would not hold the text"
    assert mono or told <= real * 1.35, "the writer would leave too much room"


def test_the_second_drawing_prompt_kept_every_rule_of_the_first():
    first, second = ((PROMPTS / "scene_code" / f"scene_v{n}.md").read_text(encoding="utf-8").splitlines() for n in (1, 2))
    assert [line for line in first[1:] if line not in second] == []
