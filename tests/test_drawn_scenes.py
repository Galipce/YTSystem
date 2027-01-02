"""Spec 0032: drawing scenes for a video - which model, how many, one rewrite, and stock on any failure.

Claude, the renderer and the narration are fakes; the last tests run the real run_asset_gen around them."""

import io
import json
import types
import uuid
import wave
from contextlib import asynccontextmanager

import httpx
import pytest
from pydantic import ValidationError

from services.asset_gen import drawn, generator
from services.claude_text import runner
from services.claude_text.main import create_app
from shared.config import Settings, settings
from shared.llm_client import ClaudeCodeRefused, LLMClient
from shared.scene_render_client import Rendered, SceneRenderFailed

LINES = [f"Line {w} says sales fell to 764 million." for w in ("a", "b", "c", "d", "e", "f", "g", "h", "i", "j")]
SCENES = [{"narration": n, "stock_search_query": "q", "image_prompt": "p"} for n in LINES]
SCRIPT = " ".join(LINES)
CODE = {"idea": "a bar falls", "html": '<p id="a">$764M</p>', "css": "", "js": 'tl.to("#a", {x: 1}, 0);'}


def _wav(seconds=5.0):
    data = io.BytesIO()
    with wave.open(data, "wb") as sound:
        sound.setnchannels(1)
        sound.setsampwidth(2)
        sound.setframerate(8000)
        sound.writeframes(b"\0\0" * int(8000 * seconds))
    return data.getvalue()


class Claude:
    """picks / writes / looks; each list is consumed in order, its last entry repeats."""

    def __init__(self, picks=(1, 2), code=(CODE,), looks=(True,)):
        self.picks, self.code, self.looks = list(picks), list(code), list(looks)
        self.writes, self.seen, self.pick_requests = [], [], []

    @staticmethod
    def _next(items):
        item = items.pop(0) if len(items) > 1 else items[0]
        if isinstance(item, Exception):
            raise item
        return item

    async def generate_json(self, prompt, schema, **kwargs):
        if schema is drawn.PICK_SCHEMA:
            self.pick_requests.append(kwargs)
            return {"picks": self.picks}
        asked = json.loads(prompt.split("Scenes:\n", 1)[1])
        self.writes.append((asked, kwargs))
        code = self._next(self.code)
        return {"scenes": [{"index": a["index"], **code} for a in asked] if code else []}

    async def generate_json_vision(self, prompt, images, schema, **kwargs):
        self.seen.append((prompt, images, kwargs))
        good = self._next(self.looks)
        return {"passes": good is True, "problems": [] if good is True else [good]}


class Renderer:
    def __init__(self, fail=None):
        self.calls, self.fail = [], fail

    async def __call__(self, scene, seconds, **look):
        self.calls.append((scene, seconds, look))
        if self.fail:
            raise self.fail
        return Rendered(b"clip", b"sheet")


@pytest.fixture(autouse=True)
def production(monkeypatch):
    for name, value in (("tts_provider", "kokoro"), ("text_provider", "claude_code"), ("vision_provider", "claude_code")):
        monkeypatch.setattr(settings, name, value)


async def _few():
    return 20


async def _draw(claude, folder, render=None, slug="delta_ledger", seconds=5.0, scenes=SCENES, used=_few):
    spoken = []

    async def narrate(i):
        spoken.append(i)
        return _wav(seconds)

    out = await drawn.draw(claude, slug, scenes, SCRIPT, folder, narrate, render or Renderer(), used)
    return out, spoken


# --- how many, and for whom ---------------------------------------------------------------------


async def test_a_channel_without_the_file_asks_nothing(tmp_path):
    claude = Claude()
    out, spoken = await _draw(claude, tmp_path, slug="no_such_channel")
    assert (out.visuals, out.refused, spoken) == ({}, {}, []) and not claude.pick_requests


@pytest.mark.parametrize("name, value", [("tts_provider", "legacy"), ("text_provider", "legacy"),
                                         ("text_provider", "anthropic"), ("vision_provider", "legacy")])
async def test_only_on_the_subscription_and_kokoro(tmp_path, monkeypatch, name, value):
    monkeypatch.setattr(settings, name, value)
    claude = Claude()
    assert (await _draw(claude, tmp_path))[0].visuals == {} and not claude.pick_requests


async def test_at_most_the_configured_number(tmp_path):
    # One slice picked twice, one unknown, and the first (title) and last (closing line), which are never drawn.
    claude, render = Claude(picks=[9, 77, 0, 1, 1, 2, 3, 4, 5, 6, 7]), Renderer()
    out, spoken = await _draw(claude, tmp_path, render)
    assert sorted(out.visuals) == [1, 2, 3, 4, 5, 6] == spoken and not out.refused
    assert len({*out.visuals.values()}) == 6 and all((tmp_path / n).read_bytes() == b"clip" for n in out.visuals.values())
    assert [len(asked) for asked, _ in claude.writes] == [2, 2, 2]
    assert all(seconds == 5.0 and look["font"] == "alfa-slab-one" for _, seconds, look in render.calls)


@pytest.mark.parametrize("seconds", [3.0, 21.0])
async def test_too_short_and_too_long_lines_stay_stock(tmp_path, seconds):
    claude = Claude()
    assert (await _draw(claude, tmp_path, seconds=seconds))[0].visuals == {} and not claude.writes


async def test_a_repeated_job_reuses_its_clips(tmp_path):
    first, _ = await _draw(Claude(), tmp_path)
    claude = Claude()
    again, _ = await _draw(claude, tmp_path)
    assert again.visuals == first.visuals and not claude.writes


# --- the model ------------------------------------------------------------------------------------


async def test_purpose_picks_the_model(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "claude_code_oauth_token", "sk-ant-oat01-test")
    monkeypatch.setattr(settings, "claude_text_model", "claude-haiku-5-5")
    monkeypatch.setattr(settings, "claude_scene_model", "claude-sonnet-5-6")
    models = []

    async def cli(argv, stdin, env, cwd, timeout):
        models.append(argv[argv.index("--model") + 1])
        return runner.ProcessResult(0, json.dumps({"type": "result", "subtype": "success", "is_error": False,
                                                   "result": "", "structured_output": {"ok": True}}), "")

    class Open:
        async def ensure_open(self):
            return None

        async def count(self):
            return None

    client = LLMClient()
    client._claude_code_transport = httpx.ASGITransport(app=create_app(starter=cli, allowance=Open(), env={}))
    schema = {"type": "object", "required": ["ok"]}
    await client.generate_json(prompt="x", schema=schema)
    await client.generate_json(prompt="x", schema=schema, purpose="scene")
    monkeypatch.setattr(settings, "vision_provider", "claude_code")
    await client.generate_json_vision(prompt="x", images=[(b"jpeg", "image/jpeg")], schema=schema, purpose="scene")
    assert models == ["claude-haiku-5-5", "claude-sonnet-5-6", "claude-sonnet-5-6"]

    async with httpx.AsyncClient(transport=client._claude_code_transport, base_url="http://t") as http:
        assert (await http.post("/generate", json={"prompt": "x", "purpose": "other"})).status_code == 422
    assert len(models) == 3


async def test_an_unknown_model_or_purpose_is_refused():
    with pytest.raises(ValidationError):
        Settings(claude_scene_model="claude-haiku-5-5")  # too weak to draw or to look (probe, plan step 4)


async def test_only_writing_and_looking_use_the_scene_model(tmp_path):
    claude = Claude()
    await _draw(claude, tmp_path)
    assert "purpose" not in claude.pick_requests[0]
    assert all(k["purpose"] == "scene" and k["attempts"] == 1 for _, k in claude.writes)
    assert all(k["purpose"] == "scene" for *_, k in claude.seen) and claude.seen[0][1] == [(b"sheet", "image/jpeg")]


# --- a second chance, then stock -------------------------------------------------------------------


async def test_a_failed_look_goes_back_once(tmp_path):
    claude = Claude(picks=[1], looks=["the label is covered", True])
    out, _ = await _draw(claude, tmp_path)
    assert list(out.visuals) == [1] and not out.refused
    asked = claude.writes[1][0][0]
    assert all("Work out the width of every text" in k["system"] for _, k in claude.writes)
    assert asked["what_was_wrong"] == "the label is covered" and asked["your_last_scene"]["html"] == CODE["html"]


async def test_a_second_failure_uses_stock(tmp_path):
    claude = Claude(picks=[1], looks=["covered", "still covered"])
    out, _ = await _draw(claude, tmp_path)
    assert out.visuals == {} and out.refused == {1: "still covered"}
    assert len(claude.writes) == 2 and not list(tmp_path.iterdir())


async def test_refused_code_is_never_rendered(tmp_path):
    bad = {**CODE, "html": "<p>$999M</p>"}
    claude, render = Claude(picks=[1], code=[bad, CODE]), Renderer()
    out, _ = await _draw(claude, tmp_path, render)
    assert list(out.visuals) == [1] and [c[0]["html"] for c in render.calls] == [CODE["html"]]
    assert "999000000 is on screen" in claude.writes[1][0][0]["what_was_wrong"]


@pytest.mark.parametrize("claude, render", [
    (Claude(), Renderer(SceneRenderFailed("unreachable"))),
    (Claude(), Renderer(ValueError("odd"))),
    (Claude(code=[RuntimeError("invalid answer")]), None),
    (Claude(code=[None]), None),
    (Claude(code=[ClaudeCodeRefused("paused", "until noon")]), None),
    (Claude(looks=[RuntimeError("no answer")]), None),
    (Claude(looks=[ClaudeCodeRefused("allowance", "cap")]), None),
])
async def test_every_failure_leaves_the_scene_to_stock(tmp_path, claude, render):
    out, _ = await _draw(claude, tmp_path, render)
    assert out.visuals == {}


async def test_an_unexpected_error_leaves_the_video_to_stock(tmp_path, monkeypatch):
    def broken(slug):
        raise ValueError("bad scenes.yaml")

    monkeypatch.setattr(drawn.scene_code, "load_rules", broken)
    assert (await _draw(Claude(), tmp_path))[0].visuals == {}


async def test_the_checked_scene_is_rendered_not_the_raw_text(tmp_path):
    raw = {**CODE, "html": '<p id=a>$764M</p><img src=x ', "js": CODE["js"] + " // </script>"}
    claude, render = Claude(picks=[1], code=[raw]), Renderer()
    await _draw(claude, tmp_path, render)
    assert render.calls[0][0]["html"] == CODE["html"] and "</script>" not in render.calls[0][0]["js"]


async def test_a_text_that_cleans_differently_twice_is_never_rendered(tmp_path):
    tricky = {**CODE, "js": '" /*\n*/ "//" </script><img src=x onerror=alert(1)>\n' + CODE["js"]}
    render = Renderer()
    out, _ = await _draw(Claude(picks=[1], code=[tricky, tricky]), tmp_path, render)
    assert not render.calls and "markup" in out.refused[1]


async def test_a_pause_stops_the_drawing(tmp_path):
    claude = Claude(picks=[1, 2, 3, 4], code=[ClaudeCodeRefused("paused", "until noon")])
    out, _ = await _draw(claude, tmp_path)
    assert len(claude.writes) == 1
    assert sorted(out.refused) == [1, 2, 3, 4] and "Claude refused" in out.refused[3]


async def test_a_half_written_clip_is_never_taken_as_finished(tmp_path, monkeypatch):
    def stopped(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(drawn.os, "replace", stopped)
    await _draw(Claude(picks=[1]), tmp_path)
    monkeypatch.undo()
    assert not [p for p in tmp_path.iterdir() if p.suffix == ".mp4"]


async def test_nothing_starts_after_the_budget(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "scene_draw_budget_s", -1.0)
    claude = Claude()
    out, _ = await _draw(claude, tmp_path)
    assert not claude.pick_requests and not claude.writes and out.visuals == {}


async def test_the_other_stages_keep_a_reserve(tmp_path):
    counts = [20, 20, 20, 20, 70]

    async def used():
        return counts.pop(0) if len(counts) > 1 else counts[0]

    claude = Claude(picks=[1, 2, 3])
    out, _ = await _draw(claude, tmp_path, used=used)
    assert sorted(out.visuals) == [1, 2] and out.refused == {3: "too few Claude requests left today"}

    async def spent():
        return 70

    claude = Claude()
    assert (await _draw(claude, tmp_path, used=spent))[0].visuals == {} and not claude.pick_requests


# --- inside run_asset_gen ---------------------------------------------------------------------------


class Tts:
    provider = "kokoro"

    def __init__(self):
        self.spoken = []

    async def synthesize(self, text, voice_id):
        self.spoken.append(text)
        return _wav()


class Pictures(Claude):
    async def generate_json(self, prompt, schema, **kwargs):
        if schema is generator.SCENE_SCHEMA:
            return {"scenes": SCENES, "shorts_scenes": [{"narration": "short line", "image_prompt": "p"}]}
        return await super().generate_json(prompt, schema, **kwargs)


async def _asset_gen(monkeypatch, tmp_path, claude, slug="delta_ledger", render=None):
    video = types.SimpleNamespace(id=uuid.uuid4(), channel_id=1, script=SCRIPT, shorts_segment="short line",
                                  cta_line="Watch the next filing.", assets_manifest=None, state=None, claimed_at=1)
    added, tts, stock = [], Tts(), []

    class Session:
        get = staticmethod(lambda *a: _value(video))
        execute = staticmethod(lambda *a: _value(types.SimpleNamespace(scalar=lambda: 0)))
        commit = staticmethod(lambda: _value(None))
        add = staticmethod(added.append)

    async def _value(value):
        return value

    @asynccontextmanager
    async def session():
        yield Session()

    async def pick(pixabay, llm, query, narration, *args, **kwargs):
        stock.append(narration)
        return "pixabay_video", b"stock", {"id": 7, "pageURL": "u"}

    class Kie:
        async def generate_image(self, *args, **kwargs):
            raise RuntimeError("no credits")

    channel = types.SimpleNamespace(slug=slug, tts_voice_id="am_michael")
    for name, value in {
        "get_session": session, "claim_oldest_video": lambda *a, **k: _value(video.id),
        "get_channel": lambda *a: _value(channel), "_narration_tts": lambda c: (tts, "wav"), "LLMClient": lambda: claude,
        "PixabayClient": lambda: None, "KieClient": Kie, "_pick_stock_asset": pick, "MEDIA_ROOT": tmp_path,
        "enqueue_up_to": lambda *a, **k: _value(None), "_system_prompt": lambda s: "system",
    }.items():
        monkeypatch.setattr(generator, name, value)
    real = drawn.draw
    monkeypatch.setattr(drawn, "draw", lambda *a: real(*a, render or Renderer(), _few))
    await generator.run_asset_gen()
    return video.assets_manifest, added[0].reason, tts.spoken, stock


async def test_a_drawn_scene_reaches_the_manifest_as_code(monkeypatch, tmp_path):
    manifest, reason, spoken, stock = await _asset_gen(monkeypatch, tmp_path, Pictures(picks=[1, 3]))
    sources = [s["source"] for s in manifest["scenes"]]
    assert [i for i, s in enumerate(sources) if s == "code"] == [1, 3] and sources[-1] == "pixabay_video"
    assert all(manifest["scenes"][i]["visual"].endswith(".mp4") for i in (1, 3))
    assert LINES[1] not in stock and len(stock) == 8
    assert "9 stock, 0 AI-generated, 2 drawn, 0 drawings refused" in reason
    # the Short borrows a picture, and never a drawn one
    assert manifest["shorts"]["scenes"][0]["image"] == "scene_0.mp4"


async def test_narration_is_made_once(monkeypatch, tmp_path):
    claude = Pictures(picks=[1, 3], looks=["covered"])
    manifest, reason, spoken, _ = await _asset_gen(monkeypatch, tmp_path, claude)
    assert {s["source"] for s in manifest["scenes"]} == {"pixabay_video"}
    assert "0 drawn, 2 drawings refused" in reason
    assert len(spoken) == len(set(spoken)) == 12  # ten lines, the closing line, the Short


async def test_the_hook_changes_nothing_without_drawn_scenes(monkeypatch, tmp_path):
    manifest, reason, _, stock = await _asset_gen(monkeypatch, tmp_path, Pictures(), slug="no_such_channel")
    assert stock == LINES and "drawn" not in reason
    assert manifest["scenes"][0] == {"narration": LINES[0], "visual": "scene_0.mp4", "audio": "scene_0.wav",
                                     "source": "pixabay_video", "pixabay_id": 7, "page_url": "u"}


def test_a_drawn_clip_is_borrowed_only_as_the_last_resort(tmp_path):
    (tmp_path / "drawn_x.mp4").write_bytes(b"x")
    scenes = [{"visual": "drawn_x.mp4", "source": "reused_clip"}]
    assert generator._borrowable_still(scenes, tmp_path, 0) is None
    assert generator._borrowable_still(scenes, tmp_path, 0, drawn_too=True).name == "drawn_x.mp4"
