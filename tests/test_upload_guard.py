"""Spec 0008, AC-5 / AC-6: a blocked video is never uploaded, the uploader
checks YouTube's hard limits itself before any call, and the review card
shows the result as text."""

import contextlib
import copy
import uuid

import pytest

import dashboard.app.main as dashboard_main
from services.uploader import generator as uploader
from shared.models import VideoState
from tests.test_youtube_metadata import video as valid_video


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


@pytest.fixture
def wired(monkeypatch):
    calls = {"youtube": 0, "alerts": []}

    def make(video):
        session = Session(video)

        @contextlib.asynccontextmanager
        async def get_session():
            yield session

        class NoYouTube:
            def __init__(self, channel):
                calls["youtube"] += 1
                raise AssertionError("YouTube must not be called")

        async def alert(text):
            calls["alerts"].append(text)
            return True

        async def get_channel(session, channel_id):
            raise AssertionError("stopped before anything else")

        monkeypatch.setattr(uploader, "get_session", get_session)
        monkeypatch.setattr(uploader, "YouTubeClient", NoYouTube)
        monkeypatch.setattr(uploader, "notify_telegram", alert)
        monkeypatch.setattr(uploader, "get_channel", get_channel)
        return session

    return make, calls


def _approved(**over):
    v = valid_video(**over)
    v.id = uuid.uuid4()
    v.channel_id = uuid.uuid4()
    v.state = VideoState.APPROVED
    v.claimed_at = None
    v.metadata_validation = over.get("metadata_validation", {"status": "passed", "hard": [], "warnings": []})
    return v


@pytest.mark.parametrize("upload", ["upload_video_by_id", "upload_shorts_by_id"])
async def test_a_blocked_approved_video_is_never_uploaded(wired, upload):
    make, calls = wired
    v = _approved(metadata_validation={"status": "blocked", "hard": ["shorts_title: 101 > 100 characters"],
                                       "warnings": []})
    session = make(v)
    with pytest.raises(uploader.MetadataBlocked, match="shorts_title: 101 > 100"):
        await getattr(uploader, upload)(v.id)
    assert calls["youtube"] == 0
    assert "shorts_title: 101 > 100 characters" in session.added[-1].reason
    assert session.added[-1].from_state == session.added[-1].to_state == VideoState.APPROVED
    assert calls["alerts"] and "stopped before YouTube" in calls["alerts"][0]


@pytest.mark.parametrize("upload", ["upload_video_by_id", "upload_shorts_by_id"])
async def test_the_uploader_checks_the_limits_itself(wired, upload):
    # Stored "passed" (or none, made before spec 0008) does not matter: what
    # is about to be sent is checked again.
    make, calls = wired
    for stored in ({"status": "passed", "hard": [], "warnings": []}, None):
        v = _approved(metadata_description="ok <b>bold</b>")
        v.metadata_validation = copy.deepcopy(stored)
        session = make(v)
        with pytest.raises(uploader.MetadataBlocked, match='description: contains "<"'):
            await getattr(uploader, upload)(v.id)
        assert calls["youtube"] == 0
        assert v.metadata_validation["status"] == "blocked"  # the claim skips it from now on
        assert session.commits == 1


async def test_a_valid_video_goes_on_to_youtube(wired):
    make, calls = wired
    v = _approved()
    make(v)
    with pytest.raises(AssertionError, match="stopped before anything else"):
        await uploader.upload_video_by_id(v.id)  # passed the guard; next step is the channel lookup
    assert calls["alerts"] == []


async def test_the_claim_skips_blocked_videos(monkeypatch):
    seen = []

    async def claim(session, *conditions):
        seen.extend(str(c.compile(compile_kwargs={"literal_binds": True})) for c in conditions)
        return None

    @contextlib.asynccontextmanager
    async def get_session():
        yield None

    monkeypatch.setattr(uploader, "claim_oldest_video", claim)
    monkeypatch.setattr(uploader, "get_session", get_session)
    assert await uploader.run_uploader() is None
    guard = next(c for c in seen if "metadata_validation" in c)
    # VERIFY r1, G-3: the meaning, not just the words - "not validated" (NULL)
    # and every non-blocked row are claimed; only blocked rows are skipped.
    assert "metadata_validation IS NULL OR" in guard
    assert "!= 'blocked'" in guard and "= 'blocked'" not in guard.replace("!= 'blocked'", "")


# --- AC-6: the review card ------------------------------------------------------

def _render(videos):
    template = dashboard_main.templates.env.get_template("review.html")
    return template.render(videos=videos, channels=[], channel_filter=None, request=None)


def _card(validation):
    v = valid_video()
    v.id = uuid.uuid4()
    v.channel = "mind_patterns"
    v.sub_niche = "x"
    v.niche = "x"
    v.video_path = None
    v.thumbnail_path = None
    v.contains_synthetic_media = True
    v.metadata_validation = validation
    from datetime import datetime, timezone
    v.created_at = datetime(2026, 12, 8, tzinfo=timezone.utc)
    return v


@pytest.mark.parametrize("validation, texts", [
    (None, ["Başlık ve açıklama: denetlenmedi"]),
    ({"status": "passed", "hard": [], "warnings": []}, ["Başlık ve açıklama: uygun"]),
    ({"status": "warnings", "hard": [], "warnings": ["tags: 3 tags, expected 10-15", "x: y"]},
     ["Başlık ve açıklama: 2 uyarı", "Uyarı: tags: 3 tags, expected 10-15", "Uyarı: x: y"]),
    ({"status": "blocked", "hard": ['description: contains "<"'], "warnings": []},
     ["Başlık ve açıklama: yüklenemez", "Engel: description: contains &#34;&lt;&#34;", "Onaylasan da yüklenmez",
      "düzeltilmiş hâli kendiliğinden üretilmez", 'class="blocked-reasons"']),
])
def test_the_review_card_shows_the_result_as_text(validation, texts):
    html = _render([_card(validation)])
    for text in texts:
        assert text in html
    if validation is None or validation["status"] != "blocked":
        assert "Onaylasan da yüklenmez" not in html


async def test_a_breaking_translation_does_not_block_and_is_not_sent(monkeypatch):
    sent = {}
    v = _approved(localizations={"fr": {"title": "é" * 101, "description": "d"},
                                 "de": {"title": "Gut", "description": "d"}})
    v.video_path = "v.mp4"
    v.sub_niche = None
    v.thumbnail_path = "t.jpg"
    session = Session(v)

    @contextlib.asynccontextmanager
    async def get_session():
        yield session

    class YouTube:
        def __init__(self, channel):
            pass

        async def upload_video(self, data, metadata):
            return "YTID0000001"

        async def set_video_thumbnail(self, *a):
            return None

        async def update_video_localizations(self, video_id, localizations):
            sent.update(localizations)

        async def add_video_to_playlist(self, *a):
            return None

    async def get_channel(session, channel_id):
        from types import SimpleNamespace
        return SimpleNamespace(slug="mind_patterns", youtube_category_id="27", youtube_playlist_id_all_episodes=None)

    async def next_publish_at(*a):
        from datetime import datetime, timezone
        return datetime(2026, 12, 9, 0, 0, tzinfo=timezone.utc)

    monkeypatch.setattr(uploader, "get_session", get_session)
    monkeypatch.setattr(uploader, "YouTubeClient", YouTube)
    monkeypatch.setattr(uploader, "get_channel", get_channel)
    monkeypatch.setattr(uploader, "_next_publish_at", next_publish_at)
    monkeypatch.setattr(uploader.Path, "read_bytes", lambda self: b"bytes")
    monkeypatch.setattr(uploader, "_sub_niche_playlist_ids", lambda slug: {})

    assert await uploader.upload_video_by_id(v.id) == "YTID0000001"
    assert sent == {"de": {"title": "Gut", "description": "d"}}
