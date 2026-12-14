"""Spec 0023 — three thumbnail variants per long-form video (AC-2), honest numbers and names with
one remake then a fallback (AC-3), no generated likeness and real people only in licensed
photos (AC-4), and a fallback whenever no image can be had, production continuing (AC-6).

Claude, the image model, Commons, the DB and the queue are faked; the renderer is real."""

import contextlib
import uuid
from io import BytesIO
from types import SimpleNamespace

import pytest
from PIL import Image

from services.thumbnail_gen import generator as thumb
from shared.commons_client import CommonsPhoto
from shared.image_client import ImageCapReached, ImageFailed, ImageRefused
from shared.models import VideoState

SCRIPT = ("Qualcomm built the modem inside every iPhone. Then Apple walked away, and $4B of orders went "
          "with it. By 2025, 73% of that business was gone. Cristiano Amon called it a transition.")


def png(colour) -> bytes:
    out = BytesIO()
    Image.new("RGB", (1536, 1024), colour).save(out, format="PNG")
    return out.getvalue()


def spec(hook="Half GONE", accent="GONE", prompt="a cracked chip on a table", names=(), person="",
         fallback=None, framing="close-up"):
    return {"framing": framing, "image_prompt": prompt, "hook": hook, "accent_word": accent,
            "names": list(names), "person": person, "fallback": fallback or {"kind": "chart", "direction": "down"}}


class LLM:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    async def generate_json(self, **kwargs):
        self.calls.append(kwargs)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return {"variants": answer}


class Images:
    provider, model = "gemini", "gemini-3.1-flash-lite-image"

    def __init__(self, results=None):
        self.results = list(results or [])
        self.prompts = []

    async def generate(self, prompt):
        self.prompts.append(prompt)
        result = self.results.pop(0) if self.results else png((40 * len(self.prompts), 90, 160))
        if isinstance(result, Exception):
            raise result
        return result


class Commons:
    def __init__(self, photo=None):
        self.photo = photo
        self.searched = []

    async def find_person_photo(self, name):
        self.searched.append(name)
        return self.photo

    async def fetch(self, photo):
        return png((200, 200, 200))


PHOTO = CommonsPhoto("File:Cristiano Amon 2023.jpg", "https://upload/x.jpg",
                     "https://commons.wikimedia.org/wiki/File:Cristiano_Amon_2023.jpg", "Jane Doe",
                     "CC BY-SA 4.0", "https://creativecommons.org/licenses/by-sa/4.0")


def video(**over):
    base = dict(id=uuid.uuid4(), title="Why Qualcomm Lost Apple", concept_anchor="Qualcomm modem exit",
                script=SCRIPT, main_actor="Qualcomm",
                thumbnail_concept={"focal_subject": "a cracked modem chip", "hook": "Half GONE",
                                   "accent_word": "GONE", "style": "editorial-subject"})
    base.update(over)
    return SimpleNamespace(**base)


async def make(v, llm, images=None, commons=None, tmp_path=None, slug="delta_ledger"):
    return await thumb.make_variants(v, slug, llm=llm, images=images if images is not None else Images(),
                                     commons=commons or Commons(), out_dir=tmp_path)


def _img(tmp_path, n):
    return Image.open(tmp_path / f"thumbnail-{n}.jpg")


# --- AC-2 -------------------------------------------------------------------------------------

async def test_three_variants_1280x720_that_differ(tmp_path):
    v = video()
    variants = await make(v, LLM([spec(), spec(hook="$4B GONE", prompt="an empty factory floor", framing="wide"),
                                  spec(hook="73% LEFT", accent="LEFT", prompt="a chip on a scale", framing="top")]),
                          tmp_path=tmp_path)
    assert len(variants) == 3
    assert [x["path"] for x in variants] == [f"{v.id}/thumbnail-{n}.jpg" for n in (1, 2, 3)]
    assert len({x["layout"] for x in variants}) == 3  # each its own layout
    assert len({x["hook"] for x in variants}) == 3
    images = [_img(tmp_path, n) for n in (1, 2, 3)]
    assert all(i.size == (1280, 720) for i in images)
    assert len({i.tobytes() for i in images}) == 3
    assert not any(x["fallback"] for x in variants)
    assert all(x["image_source"] == "gemini:gemini-3.1-flash-lite-image" for x in variants)


# --- AC-3 -------------------------------------------------------------------------------------

async def test_a_dishonest_variant_is_made_again_once(tmp_path):
    llm = LLM([spec(), spec(hook="$5B GONE"), spec(hook="73% LEFT", accent="LEFT")],
              [spec(), spec(hook="$4B GONE"), spec()])
    variants = await make(video(), llm, tmp_path=tmp_path)
    assert len(llm.calls) == 2
    assert "$5B" in llm.calls[1]["prompt"] and "variant 2 was refused" in llm.calls[1]["prompt"]
    assert variants[1]["hook"] == "$4B GONE" and not variants[1]["fallback"]


async def test_failing_twice_becomes_a_fallback_and_the_card_still_has_three(tmp_path):
    llm = LLM([spec(), spec(hook="Apple LOST", accent="LOST", names=["Samsung"]), spec()],
              [spec(), spec(hook="$9B GONE"), spec()])
    images = Images()
    variants = await make(video(), llm, images=images, tmp_path=tmp_path)
    assert len(variants) == 3 and len(llm.calls) == 2
    assert variants[1]["fallback"] is True and variants[1]["image_source"] == "fallback:refused-twice"
    assert variants[1]["hook"] == "Half GONE"  # the concept's honest hook
    assert len(images.prompts) == 2  # no image is bought for the refused variant
    assert _img(tmp_path, 2).size == (1280, 720)


async def test_every_offered_number_and_name_is_in_the_script(tmp_path):
    llm = LLM([spec(hook="$4B GONE", names=["Qualcomm"]), spec(hook="73% LEFT", accent="LEFT"),
               spec(fallback={"kind": "number", "number": "$4B"})])
    variants = await make(video(), llm, tmp_path=tmp_path)
    from shared.thumbnail_concept import honesty_problems

    for x in variants:
        assert honesty_problems([x["hook"]], x["names"], SCRIPT) == []


async def test_a_fallback_number_not_in_the_script_is_refused(tmp_path):
    bad = spec(fallback={"kind": "number", "number": "$7B"})
    llm = LLM([spec(), spec(), bad], [spec(), spec(), bad])
    variants = await make(video(), llm, tmp_path=tmp_path)
    assert variants[2]["fallback"] is True and variants[2]["image_source"] == "fallback:refused-twice"


async def test_a_concept_hook_with_an_unspoken_number_never_reaches_a_fallback(tmp_path):
    v = video(thumbnail_concept={"focal_subject": "x", "hook": "$9B GONE", "accent_word": "GONE",
                                 "style": "big-number"})
    llm = LLM(RuntimeError("claude down"))
    variants = await make(v, llm, tmp_path=tmp_path)
    assert [x["hook"] for x in variants] == ["GONE", "GONE", "GONE"]


# --- AC-4 -------------------------------------------------------------------------------------

def test_a_declared_name_is_removed_as_a_whole_word_only():
    """Review r1, Info-3b: "Apple" leaves "pineapple" whole; "Qualcomm's" still loses the name."""
    look = SimpleNamespace(image_style="Style.")
    sent = thumb._guarded_prompt(look, "Apple and Qualcomm's chip beside a pineapple", ["Apple", "Qualcomm"])
    assert "pineapple" in sent
    assert "Apple" not in sent and "Qualcomm" not in sent


async def test_the_image_prompt_carries_the_guard_and_no_names(tmp_path):
    images = Images()
    await make(video(), LLM([spec(prompt="Qualcomm's modem chip next to an Apple phone", names=["Qualcomm", "Apple"]),
                             spec(), spec()]), images=images, tmp_path=tmp_path)
    sent = images.prompts[0]
    assert "qualcomm" not in sent.lower() and "apple" not in sent.lower()
    assert "no real people" in sent and "not a photograph" in sent and "No text" in sent and "no logos" in sent
    assert sent.startswith("Editorial news illustration")  # the channel's image style


async def test_a_person_appears_only_in_a_licensed_photo(tmp_path):
    images, commons = Images(), Commons(PHOTO)
    variants = await make(video(), LLM([spec(), spec(hook="Amon's BET", accent="BET", person="Cristiano Amon",
                                                     names=["Cristiano Amon"]), spec()]),
                          images=images, commons=commons, tmp_path=tmp_path)
    assert commons.searched == ["Cristiano Amon"]
    assert variants[1]["image_source"] == "commons" and variants[1]["fallback"] is False
    assert variants[1]["photo"]["licence"] == "CC BY-SA 4.0" and variants[1]["photo"]["author"] == "Jane Doe"
    assert variants[1]["credit"] == PHOTO.credit
    assert len(images.prompts) == 2  # never a generated likeness for the person's variant


async def test_no_licensed_photo_means_the_person_is_not_shown(tmp_path):
    images = Images()
    variants = await make(video(), LLM([spec(person="Cristiano Amon", names=["Cristiano Amon"]), spec(), spec()]),
                          images=images, commons=Commons(None), tmp_path=tmp_path)
    assert variants[0]["fallback"] is True and variants[0]["image_source"] == "fallback:no-licensed-photo"
    assert variants[0]["credit"] is None
    assert len(images.prompts) == 2 and not any("amon" in p.lower() for p in images.prompts)


async def test_a_commons_download_that_is_no_image_means_no_photo(tmp_path):
    """Review r1, M-1: bytes that do not decode never reach the renderer."""
    class BrokenCommons(Commons):
        async def fetch(self, photo):
            return b"<html>rate limited</html>"

    variants = await make(video(), LLM([spec(person="Cristiano Amon", names=["Cristiano Amon"]), spec(), spec()]),
                          images=Images(), commons=BrokenCommons(PHOTO), tmp_path=tmp_path)
    assert variants[0]["fallback"] is True and variants[0]["image_source"] == "fallback:photo-fetch-failed"
    assert variants[0]["credit"] is None
    assert _img(tmp_path, 1).size == (1280, 720)


async def test_mind_patterns_refuses_a_person_the_model_sends(tmp_path):
    """VERIFY r1 F-1, review r5 Low-1/Low-2 (A-10): a Mind Patterns spec that names a person is
    refused - never a photograph, and no part of the name reaches the image model."""
    v = video(script="Daniel Kahneman showed that a loss hurts more than a gain pleases.", main_actor=None,
              thumbnail_concept={"focal_subject": "a scale", "hook": "Losses WEIGH", "accent_word": "WEIGH",
                                 "style": "symbolic-object"})
    person = spec(hook="Losses WEIGH", accent="WEIGH", prompt="Kahneman beside a tilted scale",
                  person="Daniel Kahneman", names=[], fallback={"kind": "shape"})
    clean = spec(hook="Losses WEIGH", accent="WEIGH", prompt="a tilted brass scale", fallback={"kind": "shape"})
    images, commons = Images(), Commons(PHOTO)
    llm = LLM([person, clean, person], [clean, clean, clean], [person, person, person])
    variants = await make(v, llm, images=images, commons=commons, slug="mind_patterns", tmp_path=tmp_path)
    assert "name no person" in llm.calls[1]["prompt"]
    assert commons.searched == []
    assert variants[0]["image_source"].startswith("gemini") and variants[0]["photo"] is None  # remade clean
    assert variants[1]["image_source"].startswith("gemini")
    assert variants[2]["fallback"] is True and variants[2]["image_source"] == "fallback:refused-twice"
    assert all(x["credit"] is None for x in variants)
    assert len(images.prompts) == 2 and not any("kahneman" in p.lower() for p in images.prompts)


async def test_mind_patterns_never_looks_for_a_person(tmp_path):
    v = video(script="You hold the key to a door that is already open.", main_actor=None,
              thumbnail_concept={"focal_subject": "a key", "hook": "Already OPEN", "accent_word": "OPEN",
                                 "style": "symbolic-object"})
    images = Images()
    variants = await make(v, LLM([spec(hook="Already OPEN", accent="OPEN", fallback={"kind": "shape"})] * 3),
                          images=images, slug="mind_patterns", tmp_path=tmp_path)
    assert images.prompts[0].startswith("Symbolic, non-photographic editorial illustration")
    assert [x["layout"] for x in variants] == ["left_stack", "right_stack", "center_low"]


# --- AC-6 -------------------------------------------------------------------------------------

@pytest.mark.parametrize("error", [ImageFailed("500"), ImageRefused("safety"), ImageCapReached("cap")])
async def test_no_image_makes_a_fallback_and_the_rest_carry_on(tmp_path, error):
    images = Images([png((10, 10, 10)), error, png((20, 20, 20))])
    variants = await make(video(), LLM([spec(), spec(hook="$4B GONE"), spec()]), images=images, tmp_path=tmp_path)
    assert [x["fallback"] for x in variants] == [False, True, False]
    assert variants[1]["image_source"] == f"fallback:{type(error).__name__}"
    assert _img(tmp_path, 2).size == (1280, 720)


@pytest.mark.parametrize("fallback", [
    None, {"kind": "shape"}, {"kind": "chart"}, {"kind": "chart", "direction": "sideways"},
    {"kind": "number"}, {"kind": "split", "left": "Claim"},
])
def test_a_fallback_without_a_declared_direction_draws_no_trend(fallback):
    """Review r1, M-2: a rise or fall chart only with the direction the variant spec declared."""
    fb = thumb._fallback_from(fallback, "delta_ledger")
    assert fb.kind == "shape"


@pytest.mark.parametrize("direction", ["up", "down"])
def test_a_declared_direction_is_drawn_as_declared(direction):
    assert thumb._fallback_from({"kind": "chart", "direction": direction}, "delta_ledger").direction == direction
    fb = thumb._fallback_from({"kind": "number", "direction": direction}, "delta_ledger")
    assert (fb.kind, fb.direction) == ("chart", direction)


async def test_a_failed_claude_request_still_gives_three_fallbacks(tmp_path):
    images = Images()
    variants = await make(video(), LLM(RuntimeError("claude down")), images=images, tmp_path=tmp_path)
    assert len(variants) == 3 and all(x["fallback"] for x in variants) and images.prompts == []


@pytest.fixture
def wired(monkeypatch, tmp_path):
    v = video(channel_id=uuid.uuid4(), state=VideoState.ASSEMBLED, thumbnail_path=None, claimed_at="claimed",
              brief="b", assets_manifest=None, thumbnail_variants=None, thumbnail_selected=None)
    added, calls = [], {"enqueue": []}

    class Session:
        async def get(self, model, key):
            return v

        def add(self, row):
            added.append(row)

        async def commit(self):
            pass

    @contextlib.asynccontextmanager
    async def get_session():
        yield Session()

    async def claim(session, *conditions):
        return v.id

    async def get_channel(session, channel_id):
        return SimpleNamespace(slug="delta_ledger")

    async def enqueue_up_to(*args):
        calls["enqueue"].append(args[0])

    monkeypatch.setattr(thumb, "get_session", get_session)
    monkeypatch.setattr(thumb, "claim_oldest_video", claim)
    monkeypatch.setattr(thumb, "get_channel", get_channel)
    monkeypatch.setattr(thumb, "enqueue_up_to", enqueue_up_to)
    monkeypatch.setattr(thumb, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(thumb, "CommonsClient", lambda: Commons())
    return SimpleNamespace(video=v, added=added, calls=calls)


async def test_the_video_carries_three_variants_and_the_first_is_selected(wired, monkeypatch):
    monkeypatch.setattr(thumb, "LLMClient", lambda: LLM([spec(), spec(hook="$4B GONE"), spec(hook="73% LEFT", accent="LEFT")]))
    monkeypatch.setattr(thumb, "_image_client", lambda: Images([png((1, 2, 3)), ImageCapReached("cap"), ImageCapReached("cap")]))
    assert await thumb.run_thumbnail_gen() == str(wired.video.id)
    v = wired.video
    assert len(v.thumbnail_variants) == 3 and v.thumbnail_selected == 0
    assert v.thumbnail_path == v.thumbnail_variants[0]["path"]
    assert [x["fallback"] for x in v.thumbnail_variants] == [False, True, True]
    assert v.claimed_at is None
    assert wired.calls["enqueue"] == ["generate_metadata"]  # production continues
    assert "3 variants" in wired.added[-1].reason


async def test_a_misconfigured_image_service_never_stops_production(wired, monkeypatch):
    monkeypatch.setattr(thumb, "LLMClient", lambda: LLM([spec(), spec(), spec()]))
    monkeypatch.setattr(thumb.settings, "image_model", "no-such-model")
    assert thumb._image_client() is None
    await thumb.run_thumbnail_gen()
    assert all(x["image_source"] == "fallback:no-image-service" for x in wired.video.thumbnail_variants)
    assert wired.calls["enqueue"] == ["generate_metadata"]


# --- plan step 8: the samples script makes its concept under idea_gen's rules ---------------------

async def test_the_samples_script_asks_again_for_an_unusable_concept():
    from scripts import thumbnail_samples as S

    class ConceptLLM:
        def __init__(self):
            self.answers = [{"focal_subject": "a chip", "hook": "Why Qualcomm Lost", "accent_word": "Lost",
                             "style": "editorial-subject"},
                            {"focal_subject": "a cracked chip", "hook": "Half GONE", "accent_word": "GONE",
                             "style": "editorial-subject"}]
            self.prompts = []

        async def generate_json(self, prompt, schema, **kwargs):
            self.prompts.append(prompt)
            return self.answers.pop(0)

    llm = ConceptLLM()
    styles = ("editorial-subject", "big-number", "rise-fall-chart", "claim-vs-reality")
    concept = await S._concept(llm, video(), styles)
    assert concept["hook"] == "Half GONE"
    assert "repeats the title" in llm.prompts[1]


async def test_the_samples_budget_stops_buying_images():
    from decimal import Decimal

    from scripts.thumbnail_samples import BudgetLedger

    ledger = BudgetLedger(Decimal("0.10"))
    await ledger.reserve(Decimal("0.0356"))
    await ledger.reserve(Decimal("0.0356"))
    with pytest.raises(ImageCapReached):
        await ledger.reserve(Decimal("0.0356"))
    await ledger.refund(Decimal("0.0356"))
    assert ledger.total == Decimal("0.0356")


def test_the_samples_query_names_no_column_migration_0038_adds():
    """Review r1, H-1: the samples run before migration 0038, so the query must not select the
    columns it adds (select(Video) would)."""
    from scripts.thumbnail_samples import _topics_query

    sql = str(_topics_query(1, 3).compile())
    for column in ("thumbnail_concept", "thumbnail_variants", "thumbnail_selected"):
        assert column not in sql
    assert "videos.script" in sql and "videos.title" in sql


def test_no_count_or_length_constraint_is_sent_to_claude():
    """Review r3, M-1 (A-8): the CLI drops an answer that breaks a schema constraint; the variant
    count is enforced in code."""
    import json

    text = json.dumps(thumb.VARIANTS_SCHEMA)
    assert "minItems" not in text and "maxItems" not in text and "maxLength" not in text


async def test_a_remake_with_too_few_variants_is_a_fallback(tmp_path):
    llm = LLM([spec(), spec(), spec(hook="$9B GONE")], [spec()])  # the remake answers one variant
    variants = await make(video(), llm, images=Images(), tmp_path=tmp_path)
    assert len(variants) == 3 and len(llm.calls) == 2
    assert variants[2]["fallback"] is True and variants[2]["image_source"] == "fallback:refused-twice"


async def test_mind_patterns_without_an_image_shows_its_accent_word_not_one_shape(tmp_path):
    """Owner at the AC-11 samples (fix-3): every Mind Patterns fallback showed the same rings."""
    v = video(script="You hold the key to a door that is already open. The label decides.", main_actor=None,
              thumbnail_concept={"focal_subject": "a key", "hook": "Already OPEN", "accent_word": "OPEN",
                                 "style": "symbolic-object"})
    variants = await make(v, LLM([spec(hook="Already OPEN", accent="OPEN", fallback={"kind": "shape"}),
                                  spec(hook="The LABEL Decides", accent="LABEL", fallback={"kind": "shape"}),
                                  spec(hook="Already OPEN", accent="OPEN", fallback={"kind": "shape"})]),
                          images=Images([ImageFailed("402")] * 3), slug="mind_patterns", tmp_path=tmp_path)
    assert all(x["fallback"] for x in variants)
    first, second = _img(tmp_path, 1), _img(tmp_path, 2)
    # the focal area is the channel's colour panel, and two hooks give two different pictures
    look = thumb.load_look("mind_patterns").thumbnail
    shape = tuple(int(look.shape.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    assert first.getpixel((1220, 40)) == pytest.approx(shape, abs=12)
    assert list(first.crop((560, 60, 1220, 560)).getdata()) != list(second.crop((60, 60, 700, 560)).getdata())
