"""Spec 0025 — ONE thumbnail per long-form video (CB-1) in the channel's next design (CB-2/CB-3),
with the CB-4 fallbacks; ported from spec 0023: honest numbers and names with one remake then a
fallback (0023 AC-3), no generated likeness and real people only in licensed photos (AC-4), and a
fallback whenever no image can be had, production continuing (AC-6) - PB-1 / PB-2.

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
        return answer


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


async def make(v, llm, images=None, commons=None, tmp_path=None, slug="delta_ledger", design=None, slot=None):
    design = design or ("top_banner" if slug == "delta_ledger" else "left_stack")
    variants = await thumb.make_thumbnail(v, slug, design, slot=slot, llm=llm,
                                          images=images if images is not None else Images(),
                                          commons=commons or Commons(), out_dir=tmp_path)
    assert len(variants) == 1  # CB-1: one thumbnail, always
    return variants[0]


def _img(tmp_path):
    return Image.open(tmp_path / "thumbnail-1.jpg")


def mp_video(**over):
    base = dict(script="You hold the key to a door that is already open. The label decides.", main_actor=None,
                thumbnail_concept={"focal_subject": "a key", "hook": "Already OPEN", "accent_word": "OPEN",
                                   "style": "symbolic-object"})
    base.update(over)
    return video(**base)


def mp_spec(**over):
    base = dict(hook="Already OPEN", accent="OPEN", prompt="a key in an open door", fallback={"kind": "shape"})
    base.update(over)
    return spec(**base)


# --- CB-1: one thumbnail, used as is ---------------------------------------------------------------

async def test_one_thumbnail_per_video(tmp_path):
    v = video()
    images = Images()
    t = await make(v, LLM(spec()), images=images, tmp_path=tmp_path, slot=1)
    assert t["path"] == f"{v.id}/thumbnail-1.jpg"
    assert _img(tmp_path).size == (1280, 720)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["thumbnail-1.jpg"]
    assert t["design"] == t["layout"] == "top_banner" and t["slot"] == 1
    assert not t["fallback"] and t["image_source"] == "gemini:gemini-3.1-flash-lite-image"
    assert len(images.prompts) == 1


# --- 0023 AC-3 (PB-1): honest numbers and names, one remake, then a fallback ----------------------

async def test_a_dishonest_variant_is_made_again_once(tmp_path):
    llm = LLM(spec(hook="$5B GONE"), spec(hook="$4B GONE"))
    t = await make(video(), llm, tmp_path=tmp_path)
    assert len(llm.calls) == 2
    assert "$5B" in llm.calls[1]["prompt"] and "refused" in llm.calls[1]["prompt"]
    assert t["hook"] == "$4B GONE" and not t["fallback"]


async def test_failing_twice_becomes_a_fallback(tmp_path):
    llm = LLM(spec(hook="Apple LOST", accent="LOST", names=["Samsung"]), spec(hook="$9B GONE"))
    images = Images()
    t = await make(video(), llm, images=images, tmp_path=tmp_path)
    assert len(llm.calls) == 2
    assert t["fallback"] is True and t["image_source"] == "fallback:refused-twice"
    assert t["hook"] == "Half GONE"  # the concept's honest hook
    assert t["design"] == "top_banner"  # its own fallback composition (CB-4)
    assert images.prompts == []  # no image is bought for a refused spec
    assert _img(tmp_path).size == (1280, 720)


async def test_every_offered_number_and_name_is_in_the_script(tmp_path):
    from shared.thumbnail_concept import honesty_problems

    for answer in (spec(hook="$4B GONE", names=["Qualcomm"]), spec(hook="73% LEFT", accent="LEFT"),
                   spec(fallback={"kind": "number", "number": "$4B"})):
        t = await make(video(), LLM(answer), tmp_path=tmp_path)
        assert honesty_problems([t["hook"]], t["names"], SCRIPT) == []


async def test_a_fallback_number_not_in_the_script_is_refused(tmp_path):
    bad = spec(fallback={"kind": "number", "number": "$7B"})
    t = await make(video(), LLM(bad, bad), tmp_path=tmp_path)
    assert t["fallback"] is True and t["image_source"] == "fallback:refused-twice"


async def test_a_concept_hook_with_an_unspoken_number_never_reaches_a_fallback(tmp_path):
    v = video(thumbnail_concept={"focal_subject": "x", "hook": "$9B GONE", "accent_word": "GONE",
                                 "style": "big-number"})
    t = await make(v, LLM(RuntimeError("claude down")), tmp_path=tmp_path)
    assert t["hook"] == "GONE"


# --- 0023 AC-4 (PB-1): no likeness, real people only in licensed photos --------------------------

def test_a_declared_name_is_removed_as_a_whole_word_only():
    """Review r1, Info-3b: "Apple" leaves "pineapple" whole; "Qualcomm's" still loses the name."""
    look = SimpleNamespace(image_style="Style.")
    sent = thumb._guarded_prompt(look, "Apple and Qualcomm's chip beside a pineapple", ["Apple", "Qualcomm"])
    assert "pineapple" in sent
    assert "Apple" not in sent and "Qualcomm" not in sent


async def test_the_image_prompt_carries_the_guard_and_no_names(tmp_path):
    images = Images()
    await make(video(), LLM(spec(prompt="Qualcomm's modem chip next to an Apple phone", names=["Qualcomm", "Apple"])),
               images=images, tmp_path=tmp_path)
    sent = images.prompts[0]
    assert "qualcomm" not in sent.lower() and "apple" not in sent.lower()
    assert "no real people" in sent and "not a photograph" in sent and "No text" in sent and "no logos" in sent
    assert sent.startswith("Editorial news illustration")  # the channel's image style


async def test_a_person_appears_only_in_a_licensed_photo(tmp_path):
    images, commons = Images(), Commons(PHOTO)
    t = await make(video(), LLM(spec(hook="Amon's BET", accent="BET", person="Cristiano Amon",
                                     names=["Cristiano Amon"])),
                   images=images, commons=commons, tmp_path=tmp_path)
    assert commons.searched == ["Cristiano Amon"]
    assert t["image_source"] == "commons" and t["fallback"] is False
    assert t["photo"]["licence"] == "CC BY-SA 4.0" and t["photo"]["author"] == "Jane Doe"
    assert t["credit"] == PHOTO.credit
    assert images.prompts == []  # never a generated likeness for the person


async def test_no_licensed_photo_means_the_person_is_not_shown(tmp_path):
    images = Images()
    t = await make(video(), LLM(spec(person="Cristiano Amon", names=["Cristiano Amon"])),
                   images=images, commons=Commons(None), tmp_path=tmp_path)
    assert t["fallback"] is True and t["image_source"] == "fallback:no-licensed-photo"
    assert t["credit"] is None
    assert images.prompts == []


async def test_a_commons_download_that_is_no_image_means_no_photo(tmp_path):
    """Review r1, M-1: bytes that do not decode never reach the renderer."""
    class BrokenCommons(Commons):
        async def fetch(self, photo):
            return b"<html>rate limited</html>"

    t = await make(video(), LLM(spec(person="Cristiano Amon", names=["Cristiano Amon"])),
                   images=Images(), commons=BrokenCommons(PHOTO), tmp_path=tmp_path)
    assert t["fallback"] is True and t["image_source"] == "fallback:photo-fetch-failed"
    assert t["credit"] is None
    assert _img(tmp_path).size == (1280, 720)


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
    llm = LLM(person, clean)
    t = await make(v, llm, images=images, commons=commons, slug="mind_patterns", tmp_path=tmp_path)
    assert "name no person" in llm.calls[1]["prompt"]
    assert commons.searched == []
    assert t["image_source"].startswith("gemini") and t["photo"] is None  # remade clean
    assert len(images.prompts) == 1 and "kahneman" not in images.prompts[0].lower()
    images2 = Images()
    t = await make(v, LLM(person, person), images=images2, commons=commons, slug="mind_patterns", tmp_path=tmp_path)
    assert t["fallback"] is True and t["image_source"] == "fallback:refused-twice"
    assert t["credit"] is None and images2.prompts == [] and commons.searched == []


async def test_mind_patterns_never_looks_for_a_person(tmp_path):
    images = Images()
    t = await make(mp_video(), LLM(mp_spec()), images=images, slug="mind_patterns", tmp_path=tmp_path)
    assert images.prompts[0].startswith("Symbolic, non-photographic editorial illustration")
    assert t["design"] == "left_stack"


# --- 0023 AC-6 (PB-2): no image makes a fallback, production continues ---------------------------

@pytest.mark.parametrize("error", [ImageFailed("500"), ImageRefused("safety"), ImageCapReached("cap")])
async def test_no_image_makes_a_fallback_and_the_rest_carry_on(tmp_path, error):
    t = await make(video(), LLM(spec(hook="$4B GONE")), images=Images([error]), tmp_path=tmp_path)
    assert t["fallback"] is True and t["design"] == "top_banner"
    assert t["image_source"] == f"fallback:{type(error).__name__}"
    assert _img(tmp_path).size == (1280, 720)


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


async def test_a_failed_claude_request_gives_a_fallback_and_buys_no_image(tmp_path):
    images = Images()
    t = await make(video(), LLM(RuntimeError("claude down")), images=images, tmp_path=tmp_path)
    assert t["fallback"] is True and images.prompts == []


async def test_mind_patterns_without_an_image_shows_its_accent_word_not_one_shape(tmp_path):
    """Owner at the 0023 AC-11 samples (fix-3): every Mind Patterns fallback showed the same rings."""
    t = await make(mp_video(), LLM(mp_spec()), images=Images([ImageFailed("402")]), slug="mind_patterns",
                   tmp_path=tmp_path)
    assert t["fallback"]
    look = thumb.load_look("mind_patterns").thumbnail
    shape = tuple(int(look.shape.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    first = _img(tmp_path)
    assert first.getpixel((1220, 40)) == pytest.approx(shape, abs=12)
    # two hooks give two different pictures (the accent word, not one shape on every card)
    other = tmp_path / "other"
    await make(mp_video(), LLM(mp_spec(hook="The LABEL Decides", accent="LABEL")), images=Images([ImageFailed("402")]),
               slug="mind_patterns", tmp_path=other)
    second = Image.open(other / "thumbnail-1.jpg")
    assert list(first.crop((560, 60, 1220, 560)).getdata()) != list(second.crop((560, 60, 1220, 560)).getdata())


# --- CB-2 / CB-4: the experimental designs and their fallbacks ------------------------------------

async def test_no_image_requested_for_big_word_or_before_after(tmp_path):
    images = Images()
    t = await make(mp_video(), LLM(mp_spec()), images=images, slug="mind_patterns", design="big_word",
                   tmp_path=tmp_path)
    assert (t["design"], t["fallback"], t["image_source"]) == ("big_word", False, "no-image-design")
    split = spec(hook="Half GONE", fallback={"kind": "split", "left": "Apple", "right": "GONE"})
    t = await make(video(), LLM(split), images=images, design="before_after", tmp_path=tmp_path)
    assert (t["design"], t["fallback"], t["image_source"]) == ("before_after", False, "no-image-design")
    assert images.prompts == []


async def test_big_number_with_a_script_number(tmp_path):
    images = Images()
    t = await make(video(), LLM(spec(hook="$4B GONE", fallback={"kind": "number", "number": "$4B"})),
                   images=images, design="big_number", slot=4, tmp_path=tmp_path)
    assert (t["design"], t["slot"], t["fallback"]) == ("big_number", 4, False)
    assert len(images.prompts) == 1


async def test_big_number_without_script_number_uses_design_1(tmp_path):
    no_number = spec(fallback={"kind": "number", "number": "$7B"})
    llm = LLM(no_number, no_number, spec(hook="Apple LEFT", accent="LEFT"))
    images = Images()
    t = await make(video(), llm, images=images, design="big_number", slot=4, tmp_path=tmp_path)
    assert len(llm.calls) == 3 and "Design: top_banner" in llm.calls[2]["prompt"]
    assert (t["design"], t["slot"], t["fallback"], t["hook"]) == ("top_banner", 4, True, "Apple LEFT")
    assert len(images.prompts) == 1  # the big_number image is never bought


async def test_before_after_without_its_sides_uses_design_1_fallback(tmp_path):
    one_side = spec(fallback={"kind": "split", "left": "Apple"})
    images = Images()
    t = await make(video(), LLM(one_side, one_side), images=images, design="before_after", slot=5, tmp_path=tmp_path)
    assert (t["design"], t["slot"], t["fallback"], t["hook"]) == ("top_banner", 5, True, "Half GONE")
    assert images.prompts == []


async def test_full_illustration_without_image_uses_design_1_fallback(tmp_path):
    images = Images([ImageFailed("500")])
    t = await make(mp_video(), LLM(mp_spec(hook="The LABEL", accent="LABEL")), images=images,
                   slug="mind_patterns", design="full_illustration", slot=5, tmp_path=tmp_path)
    assert (t["design"], t["slot"], t["fallback"]) == ("left_stack", 5, True)
    assert t["hook"] == "Already OPEN"  # the concept's honest hook, drawn on design 1's fallback
    assert len(images.prompts) == 1 and t["image_source"] == "fallback:ImageFailed"


async def test_other_design_without_image_own_fallback(tmp_path):
    images = Images([ImageFailed("500")])
    t = await make(video(), LLM(spec(hook="$4B GONE", fallback={"kind": "number", "number": "$4B"})),
                   images=images, design="big_number", slot=4, tmp_path=tmp_path)
    assert (t["design"], t["slot"], t["fallback"], t["hook"]) == ("big_number", 4, True, "$4B GONE")
    assert len(images.prompts) == 1  # one image request, never retried
    images = Images([ImageRefused("x")])
    t = await make(mp_video(), LLM(mp_spec()), images=images, slug="mind_patterns", design="right_stack", slot=2,
                   tmp_path=tmp_path)
    assert (t["design"], t["slot"], t["fallback"], t["hook"]) == ("right_stack", 2, True, "Already OPEN")
    assert len(images.prompts) == 1


async def test_full_illustration_draws_no_text(tmp_path):
    images = Images([png((40, 90, 160))])
    t = await make(mp_video(), LLM(mp_spec()), images=images, slug="mind_patterns", design="full_illustration",
                   tmp_path=tmp_path)
    assert (t["design"], t["fallback"]) == ("full_illustration", False)
    img = _img(tmp_path).convert("RGB")
    assert all(abs(a - b) < 20 for x in range(0, 1280, 160) for y in range(0, 720, 120)
               for a, b in zip(img.getpixel((x, y)), (40, 90, 160)))


# --- CB-3: the rotation --------------------------------------------------------------------------

def entry(slot, made_at, design=None):
    return [{"slot": slot, "made_at": made_at, "design": design or "x"}]


class Rows:
    def __init__(self, rows):
        self.rows = rows
        self.statements = []

    async def execute(self, statement):
        self.statements.append(statement)
        rows = self.rows
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: rows))


async def _slot(rows, slug="delta_ledger"):
    look = thumb.load_look(slug).thumbnail
    return await thumb.next_design(Rows(rows), video(channel_id=uuid.uuid4()), look)


async def test_rotation_order_per_channel():
    assert await _slot([]) == (1, "top_banner")
    order = [await _slot([entry(n, f"2026-12-2{n}")]) for n in (1, 2, 3, 4, 5)]
    assert order == [(2, "left_block"), (3, "split"), (4, "big_number"), (5, "before_after"), (1, "top_banner")]
    assert await _slot([entry(3, "2026-12-23")], "mind_patterns") == (4, "big_word")


async def test_rotation_survives_restart_and_other_channel():
    # the order comes from what the database holds (a restart loses nothing); older 0023 lists of
    # three and anything without a slot are ignored; the newest made_at wins whatever the row order
    rows = [entry(2, "2026-12-20T10:00"), [{"path": "a"}, {"path": "b"}, {"path": "c"}],
            entry(4, "2026-12-21T09:00"), [{"path": "old"}], entry(3, "2026-12-19")]
    assert await _slot(rows) == (5, "before_after")
    session, v = Rows([]), video(channel_id=uuid.uuid4())
    await thumb.next_design(session, v, thumb.load_look("delta_ledger").thumbnail)
    where = str(session.statements[0].compile(compile_kwargs={"literal_binds": False}))
    assert "videos.channel_id = " in where  # only this channel's videos count


async def test_slot_advances_after_fallback():
    # slot 4 (big_number) fell back to design 1: the next video still gets slot 5
    assert await _slot([entry(4, "2026-12-21", design="top_banner")]) == (5, "before_after")


def test_next_design_query_compiles_for_postgres():
    from sqlalchemy.dialects import postgresql

    sql = str(thumb._last_thumbnails_query(uuid.uuid4(), uuid.uuid4()).compile(dialect=postgresql.dialect()))
    assert "videos.thumbnail_variants IS NOT NULL" in sql
    assert "videos.channel_id = " in sql and "videos.id != " in sql
    assert "ORDER BY videos.created_at DESC" in sql and "LIMIT" in sql
    assert "->" not in sql  # no JSON path in SQL (plan R-6)


@pytest.fixture
def wired(monkeypatch, tmp_path):
    v = video(channel_id=uuid.uuid4(), state=VideoState.ASSEMBLED, thumbnail_path=None, claimed_at="claimed",
              brief="b", assets_manifest=None, thumbnail_variants=None, thumbnail_selected=None)
    added, calls = [], {"enqueue": []}

    class Session:
        rows: list = []

        async def execute(self, statement):
            rows = Session.rows
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: rows))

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
    return SimpleNamespace(video=v, added=added, calls=calls, session=Session)


async def test_design_and_slot_recorded(wired, monkeypatch):
    wired.session.rows = [entry(2, "2026-12-20")]
    monkeypatch.setattr(thumb, "LLMClient", lambda: LLM(spec(hook="$4B GONE")))
    monkeypatch.setattr(thumb, "_image_client", lambda: Images())
    assert await thumb.run_thumbnail_gen() == str(wired.video.id)
    v = wired.video
    assert len(v.thumbnail_variants) == 1 and v.thumbnail_selected == 0
    t = v.thumbnail_variants[0]
    assert (t["slot"], t["design"]) == (3, "split") and t["made_at"]
    assert v.thumbnail_path == t["path"]
    assert v.claimed_at is None
    assert wired.calls["enqueue"] == ["generate_metadata"]  # production continues
    assert "slot 3 split" in wired.added[-1].reason


async def test_failed_run_repeats_its_slot(wired, monkeypatch):
    wired.session.rows = [entry(1, "2026-12-20")]

    async def boom(*a, **k):
        raise RuntimeError("render crashed")

    monkeypatch.setattr(thumb, "LLMClient", lambda: LLM())
    monkeypatch.setattr(thumb, "make_thumbnail", boom)
    with pytest.raises(RuntimeError):
        await thumb.run_thumbnail_gen()
    assert wired.video.thumbnail_variants is None and wired.added == []  # no slot recorded
    # documents the retry's slot: the same rows as before the failed run, since it wrote nothing
    look = thumb.load_look("delta_ledger").thumbnail
    assert await thumb.next_design(wired.session(), wired.video, look) == (2, "left_block")


async def test_a_misconfigured_image_service_never_stops_production(wired, monkeypatch):
    monkeypatch.setattr(thumb, "LLMClient", lambda: LLM(spec()))
    monkeypatch.setattr(thumb.settings, "image_model", "no-such-model")
    assert thumb._image_client() is None
    await thumb.run_thumbnail_gen()
    assert [x["image_source"] for x in wired.video.thumbnail_variants] == ["fallback:no-image-service"]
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
    """Review r3, M-1 (A-8): the CLI drops an answer that breaks a schema constraint; lengths and
    counts are enforced in code."""
    import json

    text = json.dumps(thumb.SPEC_SCHEMA)
    assert "minItems" not in text and "maxItems" not in text and "maxLength" not in text


# --- live CB-6 samples (VERIFY round 2, fix-2) ----------------------------------------------------

def test_the_spec_schema_has_no_enum():
    """L-1: the CLI answers nothing when an answer breaks an enum (Known trap A-8)."""
    import json

    assert "enum" not in json.dumps(thumb.SPEC_SCHEMA)


@pytest.mark.parametrize("kind", ["word", "big_word", "", None])
def test_an_unknown_fallback_kind_is_the_neutral_shape(kind):
    assert thumb._fallback_from({"kind": kind}, "delta_ledger").kind == "shape"
    assert thumb._fallback_from({"kind": kind}, "mind_patterns").kind == "shape"


async def test_a_blank_name_does_not_refuse_an_honest_spec(tmp_path):
    """L-2 / review round 2, finding 1: the live answer held names ['""'] (two quote characters)."""
    llm = LLM(spec(hook="$4B GONE", names=['""', "", "  ", "''"], fallback={"kind": "number", "number": "$4B"}))
    t = await make(video(), llm, design="big_number", tmp_path=tmp_path)
    assert len(llm.calls) == 1 and (t["design"], t["fallback"]) == ("big_number", False)
    # a real undeclared name is still refused
    llm = LLM(spec(hook="$4B GONE", names=['""', "Samsung"], fallback={"kind": "number", "number": "$4B"}),
              spec(hook="$4B GONE", names=["Samsung"], fallback={"kind": "number", "number": "$4B"}))
    llm.answers.append(spec(hook="Half GONE"))  # the design-1 spec after big_number is refused twice
    llm.answers.append(spec(hook="Half GONE"))
    t = await make(video(), llm, design="big_number", tmp_path=tmp_path)
    assert "Samsung" in llm.calls[1]["prompt"] and t["design"] == "top_banner"


# --- live sample run 2 (VERIFY round 3, fix-4) ----------------------------------------------------

async def test_a_quoted_empty_person_is_nobody(tmp_path):
    """L-5: the model writes person '""' - no refusal, no Commons search, on either channel."""
    commons = Commons(PHOTO)
    llm = LLM(spec(hook="$4B GONE", person='""', names=['""'], fallback={"kind": "number", "number": "$4B"}))
    t = await make(video(), llm, commons=commons, design="big_number", tmp_path=tmp_path)
    assert len(llm.calls) == 1 and commons.searched == []
    assert (t["design"], t["fallback"], t["image_source"]) == ("big_number", False, "gemini:gemini-3.1-flash-lite-image")
    llm = LLM(mp_spec(person='""'))
    t = await make(mp_video(), llm, commons=commons, slug="mind_patterns", tmp_path=tmp_path)
    assert len(llm.calls) == 1 and not t["fallback"] and commons.searched == []


async def test_a_number_in_words_is_no_big_number(tmp_path):
    """L-6: "one and a half percent" is honest but no big number - asked again, then design 1."""
    v = video(script=SCRIPT + " Growth fell to one and a half percent.")
    words_number = spec(hook="Growth FELL", accent="FELL", fallback={"kind": "number", "number": "one and a half percent"})
    llm = LLM(words_number, words_number, spec(hook="Apple LEFT", accent="LEFT"))
    t = await make(v, llm, design="big_number", tmp_path=tmp_path)
    assert "digits" in llm.calls[1]["prompt"]
    assert (t["design"], t["fallback"]) == ("top_banner", True)
