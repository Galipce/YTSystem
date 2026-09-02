"""The no-text ban has to reach the model that draws the image.

The channel prompts already forbade on-image text, and that ban was
strengthened once to name the subjects that exist to carry words - notes,
signs, whiteboards, book covers, a hand writing. It leaked anyway: a Mind
Patterns video generated on 2026-09-02 at 03:40, with the strengthened
wording verified present in the running container, produced a page of a
botany textbook covered in headings, figure captions and handwriting.

Telling the model that *writes* the prompt not to pick such a subject is
not the same instruction as telling the model that *draws* the image not
to render letters, and only the second one is ever seen by the image
model. So the constraint is appended at the point of generation, where no
scene can be missing it.
"""

import inspect

from services.asset_gen.generator import NO_TEXT_SUFFIX, _image_prompt, run_asset_gen


def test_the_constraint_is_appended():
    out = _image_prompt("A woman by a window, warm morning light")

    assert out.startswith("A woman by a window, warm morning light")
    assert NO_TEXT_SUFFIX in out


def test_it_reads_as_one_sentence_not_a_run_on():
    """The scene prompt may or may not end in a full stop; the result has
    to be clean prose either way, because a malformed tail is itself
    something image models render literally."""
    assert _image_prompt("A quiet kitchen.").count("..") == 0
    assert _image_prompt("A quiet kitchen").startswith("A quiet kitchen.")
    assert _image_prompt("A quiet kitchen.  ").count("..") == 0


def test_the_ban_names_what_models_actually_render():
    for word in ("text", "letters", "numbers", "captions", "watermarks"):
        assert word in NO_TEXT_SUFFIX.lower()


def test_both_generation_call_sites_use_it():
    """Long-form and Shorts both generate images; a constraint applied to
    only one of them is the same bug in half the output."""
    source = inspect.getsource(run_asset_gen)

    assert source.count("_image_prompt(") == 2, (
        "every kie.generate_image call must go through _image_prompt"
    )
    assert 'kie.generate_image(scene["image_prompt"]' not in source
    assert 'kie.generate_image(\n            shorts_scene["image_prompt"]' not in source
