"""Spec 0033 - the third channel: complete, and nothing like the two others."""

from datetime import date
from io import BytesIO
from itertools import combinations
from types import SimpleNamespace

import pytest
import yaml
from PIL import Image

from scripts import bootstrap_channels
from services.idea_gen.generator import _offer_context
from services.scene_render import main as scene_render
from services.thumbnail_gen import generator as thumbs
from shared import concepts as C
from shared import look as L
from shared import scene_code
from shared.calendar import load_calendar
from shared.format_rules import load_format
from shared.structures import load_structures

SLUG = "line_item"
ROOT = L.ROOT
PROMPTS = ("script_gen/line_item_v1", "idea_gen/line_item_v1", "asset_gen/line_item_v1", "asset_gen/line_item_relevance_v1",
           "metadata_gen/line_item_v1", "quality_gate/line_item_coherence_v1", "thumbnail_gen/line_item_v3")


def _channel(slug):
    return SimpleNamespace(slug=slug, tts_voice_id=bootstrap_channels.KOKORO_VOICES[slug])


@pytest.mark.parametrize("other", ["mind_patterns", "delta_ledger"])
def test_it_shares_nothing_with_another_channel(other):
    shared = [line for line in L.compare_channels(_channel(SLUG), _channel(other)) if line[0] == "attention"]
    assert shared == []
    mine, theirs = L.load_look(SLUG).thumbnail, L.load_look(other).thumbnail
    assert not set(mine.designs) & set(theirs.designs) and mine.hook_font != theirs.hook_font


def test_every_file_and_prompt_is_there():
    assert load_format(SLUG) and load_calendar(SLUG) and len(load_structures(SLUG)) >= 4
    assert scene_code.load_rules(SLUG).max_scenes == 8
    for name in PROMPTS:
        assert (ROOT / "prompts" / f"{name}.md").stat().st_size > 500


def test_every_line_has_a_source_and_a_document():
    concepts = C.load_concepts(SLUG)
    documents = {s["area"] for s in C.active_sub_niches(SLUG)}
    assert len(concepts) >= 30 and {c.area for c in concepts} == documents <= set(C.AREAS)
    labels = [C.normalize(label) for c in concepts for label in c.labels]
    assert len(labels) == len(set(labels))
    assert C.unused(concepts, set()) == concepts
    for c in concepts:
        assert 1933 <= c.year <= date.today().year + 1 and len(c.source_line) < 260 and len(c.name) <= 30
        assert "(" not in c.name  # the search seed is cut at the first bracket


def test_every_description_says_it_is_no_advice():
    concept = C.load_concepts(SLUG)[0]
    text = C.with_source_line("What the line is.\nSource: made up by the model", concept)
    assert text.endswith("not financial, tax or legal advice.") and "made up" not in text
    assert C.source_line_problem(text, concept) is None
    assert C.source_line_problem(text.replace(", tax or legal", ""), concept)
    assert all(not c.note for c in C.load_concepts("mind_patterns"))


def test_the_printed_form_of_401k_counts_as_the_name():
    match = C.find(C.load_concepts(SLUG), "401(k) Match")
    assert match.name == "401k Match" and C.find(C.load_concepts(SLUG), "401(k) Vesting").name == "Vesting"


def test_the_brief_cites_the_source_without_the_note():
    concept = C.load_concepts(SLUG)[0]
    assert concept.note and concept.note not in concept.citation and concept.citation in concept.source_line


def test_figures_written_as_the_prompt_asks_can_be_drawn():
    prompt = (ROOT / "prompts" / "script_gen" / "line_item_v1.md").read_text(encoding="utf-8")
    assert "$41.80, 6.2%, $2,400, 2027" in prompt
    html = "<p id=\"a\">$41.80</p><p>6.2%</p><p>$2,400</p><p>2027</p>"
    scene = {"html": html, "css": "", "js": 'tl.to("#a", {x: 1}, 0);'}
    assert scene_code.problems(scene, "It took $41.80, which is 6.2% of something near $2,400 in 2027.") == []


def test_the_pilot_publishes_twice_a_week():
    doc = yaml.safe_load((ROOT / "config" / "channels" / SLUG / "calendar.yaml").read_text(encoding="utf-8"))
    assert len(doc["long_form"]["weekdays"]) == 2


def test_the_clinical_rule_goes_to_mind_patterns_only():
    said = {slug: "clinical" in _offer_context(C.load_concepts(slug), C.active_sub_niches(slug)) for slug in ("mind_patterns", SLUG)}
    assert said == {"mind_patterns": True, SLUG: False}


def test_no_line_of_one_channel_is_offered_by_another():
    areas = {slug: {c.area for c in C.load_concepts(slug)} for slug in ("mind_patterns", SLUG)}
    assert all(not a & b for a, b in combinations(areas.values(), 2))


def test_the_rules_forbid_advice():
    sources = yaml.safe_load((ROOT / "config" / "channels" / SLUG / "sources.yaml").read_text(encoding="utf-8"))
    assert "never tells the viewer" in " ".join(sources["no_advice_rule"].split())
    # The rule itself, not the bare word: "no 'not advice' line" once satisfied this test without any rule.
    for name, rule in (("script_gen", "**Explain, never advise"), ("metadata_gen", "**Explain, never advise"), ("idea_gen", "- No advice,")):
        assert rule in (ROOT / "prompts" / name / "line_item_v1.md").read_text(encoding="utf-8")


def test_the_script_prompt_asks_for_the_legal_meaning_and_a_story_that_adds_up():
    """Review of the live sample (VERIFY round 2): right sums around a wrong definition, an invented person told as real."""
    prompt = (ROOT / "prompts" / "script_gen" / "line_item_v1.md").read_text(encoding="utf-8")
    for rule in ("Define the line as the law or the agency defines it", "Examples are invented and say so aloud",
                 "The story produces every figure in it", "never contradicted or loosened",
                 "The Short is watched alone: it says that its example is invented"):
        assert rule in prompt


def test_it_starts_closed():
    new = bootstrap_channels.CHANNELS[SLUG]
    assert new["new_status"] == "placeholder" and new["keys_required"] is False
    bootstrap_channels.check_kokoro_voices(bootstrap_channels.KOKORO_VOICES)


def test_its_scenes_are_drawn_in_its_own_font():
    fonts = {slug: L.load_look(slug).thumbnail.hook_font for slug in bootstrap_channels.CHANNELS}
    assert len(set(fonts.values())) == 3 and set(fonts.values()) <= set(scene_render.FONTS)
    dockerfile = (ROOT / "services" / "scene_render" / "Dockerfile").read_text(encoding="utf-8")
    assert scene_render.FONTS[fonts[SLUG]] in dockerfile


def test_its_thumbnails_name_no_person_and_every_design_is_described():
    video = SimpleNamespace(script="Say your payslip reads forty dollars.")
    spec = {"hook": "WHO TOOK IT", "accent_word": "TOOK", "person": "Jane Doe", "names": [], "fallback": {"kind": "shape"}}
    assert any("no person" in p for p in thumbs._spec_problems(spec, video, SLUG))
    assert set(L.load_look(SLUG).thumbnail.designs) <= set(thumbs.DESIGN_NOTES)


def test_the_frame_fallback_has_a_layout_of_its_own():
    frame = BytesIO()
    Image.new("RGB", (1280, 720), (90, 90, 90)).save(frame, format="PNG")
    look = L.load_look(SLUG).thumbnail
    img = Image.open(BytesIO(thumbs.burn_text(frame.getvalue(), "ESCROW SHORTAGE", look=look)))
    dark = tuple(int(look.box[i:i + 2], 16) for i in (1, 3, 5))
    near = lambda a: all(abs(x - y) < 20 for x, y in zip(a, dark))  # noqa: E731
    assert near(img.getpixel((5, 5))) and near(img.getpixel((5, 715))) and not near(img.getpixel((1200, 700)))
