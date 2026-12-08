"""Spec 0009: with no Kie.ai key, or Kie.ai failing, the thumbnail comes from a frame of the
video's own footage; with Kie.ai answering, nothing changes.

Frames come from real tiny files (ffmpeg testsrc clip, Pillow PNG) — ffmpeg is in the test image.
Kie.ai, the LLM, the DB and the queue are faked."""

import contextlib
import shutil
import subprocess
import uuid
from io import BytesIO
from types import SimpleNamespace

import pytest
from PIL import Image

from services.thumbnail_gen import generator as thumb
from shared.config import settings
from shared.models import VideoState

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def _clip(path, seconds=2):
    """A clip whose colour changes over time: red for the first half, blue for the second,
    so the middle frame is distinguishable from the first."""
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-y",
            "-f", "lavfi", "-i", f"color=c=red:s=320x180:d={seconds / 2}:r=10",
            "-f", "lavfi", "-i", f"color=c=blue:s=320x180:d={seconds / 2}:r=10",
            "-filter_complex", "[0:v][1:v]concat=n=2:v=1[v]", "-map", "[v]",
            "-pix_fmt", "yuv420p", str(path),
        ],
        check=True,
    )
    return path


def _png(path, colour=(0, 200, 0)):
    Image.new("RGB", (320, 180), colour).save(path, format="PNG")
    return path


def _dominant(image_bytes):
    r, g, b = Image.open(BytesIO(image_bytes)).convert("RGB").resize((1, 1)).getpixel((0, 0))
    return max((("red", r), ("green", g), ("blue", b)), key=lambda kv: kv[1])[0]


def _manifest(*visuals):
    return {"scenes": [{"visual": v, "narration": "x"} for v in visuals]}


# --- _frame_source / _extract_frame ------------------------------------------------------


@needs_ffmpeg
def test_the_frame_is_taken_from_the_middle_of_the_clip(tmp_path):
    _clip(tmp_path / "scene_0.mp4")
    frame = thumb._extract_frame(tmp_path / "scene_0.mp4")
    # 2 s clip, red then blue: the middle (1 s) is blue, the first frame would be red.
    assert _dominant(frame) == "blue"


def test_a_still_scene_before_the_first_clip_is_used_as_is(tmp_path):
    _png(tmp_path / "scene_0.png")
    (tmp_path / "scene_1.mp4").write_bytes(b"not used")
    source = thumb._frame_source(_manifest("scene_0.png", "scene_1.mp4"), tmp_path)
    assert source.name == "scene_0.png"
    assert _dominant(thumb._extract_frame(source)) == "green"


def test_scenes_missing_on_disk_are_skipped(tmp_path):
    (tmp_path / "scene_1.mp4").write_bytes(b"x")
    source = thumb._frame_source(_manifest("scene_0.mp4", "scene_1.mp4"), tmp_path)
    assert source.name == "scene_1.mp4"


@pytest.mark.parametrize("manifest", [None, {}, {"scenes": []}, _manifest("scene_0.mp4")])
def test_no_usable_scene_is_a_named_error(tmp_path, manifest):
    with pytest.raises(thumb.ThumbnailSourceMissing):
        thumb._frame_source(manifest, tmp_path)


@needs_ffmpeg
def test_an_unreadable_clip_is_a_named_error(tmp_path):
    (tmp_path / "scene_0.mp4").write_bytes(b"not a video")
    with pytest.raises(thumb.ThumbnailSourceMissing, match="scene_0.mp4"):
        thumb._extract_frame(tmp_path / "scene_0.mp4")


# --- run_thumbnail_gen --------------------------------------------------------------------


class Session:
    def __init__(self, video):
        self.video = video
        self.added = []
        self.commits = 0

    async def get(self, model, key):
        return self.video

    def add(self, row):
        self.added.append(row)

    async def commit(self):
        self.commits += 1


class LLM:
    async def generate_json(self, **kwargs):
        return {"thumbnail_text": "Bad At Math", "image_prompt": "a student"}


@pytest.fixture
def wired(monkeypatch, tmp_path):
    video = SimpleNamespace(
        id=uuid.uuid4(), channel_id=uuid.uuid4(), state=VideoState.ASSEMBLED,
        title="t", concept_anchor="c", brief="b", thumbnail_path=None,
        claimed_at="claimed", assets_manifest=_manifest("scene_0.mp4", "scene_1.mp4"),
    )
    session = Session(video)
    calls = {"kie": 0, "download": 0, "enqueue": [], "claim": None}
    (tmp_path / str(video.id)).mkdir()

    @contextlib.asynccontextmanager
    async def get_session():
        yield session

    async def claim(session_, *conditions):
        calls["claim"] = [str(c) for c in conditions]
        return video.id

    async def get_channel(session_, channel_id):
        return SimpleNamespace(slug="mind_patterns", thumbnail_accent_color="#C41E1E")

    class Kie:
        result = "ok"

        async def generate_image(self, prompt, **kwargs):
            calls["kie"] += 1
            calls["kie_kwargs"] = kwargs
            if Kie.result != "ok":
                raise Kie.result
            return ["https://kie.example/img.png"]

    async def download(url):
        calls["download"] += 1
        buf = BytesIO()
        Image.new("RGB", (1280, 720), (0, 200, 0)).save(buf, format="PNG")
        return buf.getvalue()

    async def enqueue_up_to(*args):
        calls["enqueue"].append(args[:3])

    monkeypatch.setattr(thumb, "get_session", get_session)
    monkeypatch.setattr(thumb, "claim_oldest_video", claim)
    monkeypatch.setattr(thumb, "get_channel", get_channel)
    monkeypatch.setattr(thumb, "LLMClient", LLM)
    monkeypatch.setattr(thumb, "KieClient", Kie)
    monkeypatch.setattr(thumb, "_download", download)
    monkeypatch.setattr(thumb, "enqueue_up_to", enqueue_up_to)
    monkeypatch.setattr(thumb, "_system_prompt", lambda slug: "system")
    monkeypatch.setattr(thumb, "MEDIA_ROOT", tmp_path)
    return SimpleNamespace(video=video, session=session, calls=calls, kie=Kie,
                           dir=tmp_path / str(video.id))


def _reason(session):
    return [row.reason for row in session.added][-1]


@needs_ffmpeg
async def test_no_key_uses_the_first_video_scene_frame_and_never_calls_kie(wired, monkeypatch):
    monkeypatch.setattr(settings, "kie_api_key", "")
    _clip(wired.dir / "scene_0.mp4")
    assert await thumb.run_thumbnail_gen() == str(wired.video.id)
    assert wired.calls["kie"] == 0 and wired.calls["download"] == 0
    # the burned thumbnail's background is the clip's middle frame (blue), not Kie's (green)
    img = Image.open(wired.dir / "thumbnail.jpg").convert("RGB")
    assert _dominant_region(img) == "blue"


def _dominant_region(img):
    # top-right corner: away from the bottom-left text box
    crop = img.crop((900, 0, 1280, 300))
    buf = BytesIO()
    crop.save(buf, format="PNG")
    return _dominant(buf.getvalue())


@needs_ffmpeg
@pytest.mark.parametrize("error", [RuntimeError("boom"), TimeoutError()])
async def test_kie_failure_falls_back_to_the_frame(wired, monkeypatch, error):
    monkeypatch.setattr(settings, "kie_api_key", "key")
    wired.kie.result = error
    _clip(wired.dir / "scene_0.mp4")
    assert await thumb.run_thumbnail_gen() == str(wired.video.id)
    assert wired.calls["kie"] == 1
    assert _dominant_region(Image.open(wired.dir / "thumbnail.jpg").convert("RGB")) == "blue"
    assert f"source=frame scene_0.mp4 (kie failed: {type(error).__name__})" in _reason(wired.session)


@needs_ffmpeg
async def test_fallback_output_is_burned_1280x720_at_the_usual_path_with_source_in_history(wired, monkeypatch):
    monkeypatch.setattr(settings, "kie_api_key", "")
    _clip(wired.dir / "scene_0.mp4")
    await thumb.run_thumbnail_gen()
    img = Image.open(wired.dir / "thumbnail.jpg")
    assert img.format == "JPEG" and img.size == (1280, 720)
    # the accent box is burned bottom-left, in the channel colour
    r, g, b = img.convert("RGB").getpixel((70, 650))
    assert r > 150 and g < 80 and b < 80
    assert wired.video.thumbnail_path == f"{wired.video.id}/thumbnail.jpg"
    assert _reason(wired.session) == (
        "thumbnail_gen: text='Bad At Math' source=frame scene_0.mp4 (kie: not configured)"
    )


async def test_a_portrait_source_is_cropped_to_16_9_not_squashed(wired, monkeypatch):
    """Review round 1, F-1: Pixabay sources are not always 16:9. A 9:16 still with red / green /
    blue thirds: a centre crop keeps only the green middle; a plain resize would put red at the
    top of the thumbnail."""
    monkeypatch.setattr(settings, "kie_api_key", "")
    img = Image.new("RGB", (180, 320), (0, 200, 0))
    img.paste((200, 0, 0), (0, 0, 180, 107))
    img.paste((0, 0, 200), (0, 214, 180, 320))
    img.save(wired.dir / "scene_0.png", format="PNG")
    wired.video.assets_manifest = _manifest("scene_0.png")
    await thumb.run_thumbnail_gen()
    out = Image.open(wired.dir / "thumbnail.jpg").convert("RGB")
    assert out.size == (1280, 720)
    for xy in [(1200, 10), (640, 10), (1200, 360)]:  # top edge and right middle, away from the text box
        r, g, b = out.getpixel(xy)
        assert g > 150 and r < 80 and b < 80, (xy, (r, g, b))


@needs_ffmpeg
async def test_an_unreadable_first_clip_falls_through_to_the_next_scene(wired, monkeypatch):
    """Review round 1, F-2 / CB-4: the job fails only when no scene gives a frame."""
    monkeypatch.setattr(settings, "kie_api_key", "")
    (wired.dir / "scene_0.mp4").write_bytes(b"truncated")
    _clip(wired.dir / "scene_1.mp4")
    assert await thumb.run_thumbnail_gen() == str(wired.video.id)
    assert _dominant_region(Image.open(wired.dir / "thumbnail.jpg").convert("RGB")) == "blue"
    assert "source=frame scene_1.mp4 (kie: not configured)" in _reason(wired.session)


async def test_a_truncated_still_falls_through_to_the_next_scene(wired, monkeypatch):
    """VERIFY round 1, V-1 / CB-4: a half-written JPEG passes Pillow's verify() but cannot be
    decoded; it must count as unusable, not fail the job before the next scene is tried."""
    monkeypatch.setattr(settings, "kie_api_key", "")
    buf = BytesIO()
    Image.new("RGB", (320, 180), (200, 0, 0)).save(buf, format="JPEG")
    (wired.dir / "scene_0.jpg").write_bytes(buf.getvalue()[: len(buf.getvalue()) // 2])
    _png(wired.dir / "scene_1.png")
    wired.video.assets_manifest = _manifest("scene_0.jpg", "scene_1.png")
    assert await thumb.run_thumbnail_gen() == str(wired.video.id)
    assert _dominant_region(Image.open(wired.dir / "thumbnail.jpg").convert("RGB")) == "green"
    assert "source=frame scene_1.png (kie: not configured)" in _reason(wired.session)


@needs_ffmpeg
async def test_every_scene_unreadable_fails_clearly_and_writes_nothing(wired, monkeypatch):
    monkeypatch.setattr(settings, "kie_api_key", "")
    (wired.dir / "scene_0.mp4").write_bytes(b"truncated")
    (wired.dir / "scene_1.mp4").write_bytes(b"truncated")
    with pytest.raises(thumb.ThumbnailSourceMissing, match="scene_0.mp4.*scene_1.mp4"):
        await thumb.run_thumbnail_gen()
    assert not (wired.dir / "thumbnail.jpg").exists()
    assert wired.session.commits == 0


async def test_nothing_usable_fails_clearly_and_writes_nothing(wired, monkeypatch):
    monkeypatch.setattr(settings, "kie_api_key", "")
    # manifest names scene_0.mp4 / scene_1.mp4, neither exists on disk
    with pytest.raises(thumb.ThumbnailSourceMissing, match="no scene visual"):
        await thumb.run_thumbnail_gen()
    assert not (wired.dir / "thumbnail.jpg").exists()
    assert wired.video.thumbnail_path is None
    assert wired.video.state == VideoState.ASSEMBLED
    assert wired.session.commits == 0 and wired.session.added == []
    assert wired.calls["enqueue"] == []


async def test_kie_success_path_is_unchanged(wired, monkeypatch):
    monkeypatch.setattr(settings, "kie_api_key", "key")
    await thumb.run_thumbnail_gen()
    assert wired.calls["kie"] == 1 and wired.calls["download"] == 1
    assert wired.calls["kie_kwargs"] == {"aspect_ratio": "16:9", "resolution": "1K"}
    assert _dominant_region(Image.open(wired.dir / "thumbnail.jpg").convert("RGB")) == "green"
    assert _reason(wired.session) == "thumbnail_gen: text='Bad At Math' source=kie"


async def test_claim_state_and_metadata_enqueue_unchanged(wired, monkeypatch):
    monkeypatch.setattr(settings, "kie_api_key", "key")
    await thumb.run_thumbnail_gen()
    claim = " ".join(wired.calls["claim"])
    assert "videos.state" in claim and "videos.thumbnail_path IS NULL" in claim
    assert wired.video.claimed_at is None
    row = wired.session.added[-1]
    assert row.from_state == VideoState.ASSEMBLED and row.to_state == VideoState.ASSEMBLED
    assert wired.session.commits == 1
    assert wired.calls["enqueue"] == [("generate_metadata", "metadata_gen", 3)]
