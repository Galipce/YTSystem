import uuid
from datetime import datetime, timezone

import pytest

from services.uploader.generator import (
    DEFAULT_PUBLISH_HOUR_LOCAL,
    PRIVACY_STATUS,
    PUBLISH_HOUR_LOCAL_BY_SLUG,
    PUBLISH_TIMEZONE,
    _build_metadata,
    _build_shorts_metadata,
    _format_chapters,
    _next_publish_at,
)
from shared.models import Video

FAKE_PUBLISH_AT = "2026-08-24T23:00:00.000Z"


class _FakeChannelForSchedule:
    """_next_publish_at needs a channel's slug (to pick its prime hour)
    and its id (to scope the MAX query)."""

    def __init__(self, slug):
        self.slug = slug
        self.id = uuid.uuid4()


class _FakeScalarSession:
    """Just enough of AsyncSession for _next_publish_at - it only ever
    calls `await session.scalar(...)` once, for the MAX of one column."""

    def __init__(self, scalar_result):
        self._scalar_result = scalar_result

    async def scalar(self, query):
        return self._scalar_result


@pytest.mark.asyncio
async def test_next_publish_at_queues_one_day_after_the_latest_scheduled_slot():
    """The example from the user's own instruction (2026-08-23): a
    channel's latest scheduled video is 2026-08-23 19:00 ET -> the next
    upload should land 2026-08-24 19:00 ET, not "now + a delay"."""
    channel = _FakeChannelForSchedule("mind_patterns")
    latest = datetime(2026, 8, 23, 19, 0, tzinfo=PUBLISH_TIMEZONE)
    session = _FakeScalarSession(latest)

    result = await _next_publish_at(session, channel, Video.scheduled_publish_at)

    result_local = result.astimezone(PUBLISH_TIMEZONE)
    assert result_local.hour == PUBLISH_HOUR_LOCAL_BY_SLUG["mind_patterns"]
    # Never lands in the past, however long approval took, so the date is
    # "the day after the last slot" only while that is still ahead of now.
    assert result_local > datetime.now(timezone.utc).astimezone(PUBLISH_TIMEZONE)


@pytest.mark.asyncio
async def test_next_publish_at_falls_back_to_nearest_upcoming_slot_with_no_prior_video():
    channel = _FakeChannelForSchedule("mind_patterns")
    session = _FakeScalarSession(None)

    result = await _next_publish_at(session, channel, Video.scheduled_publish_at)

    result_local = result.astimezone(PUBLISH_TIMEZONE)
    now_local = datetime.now(timezone.utc).astimezone(PUBLISH_TIMEZONE)
    assert result_local.hour == PUBLISH_HOUR_LOCAL_BY_SLUG["mind_patterns"]
    assert result_local >= now_local  # never schedules into the past


@pytest.mark.asyncio
async def test_each_channel_publishes_at_its_own_prime_hour(delta_ledger_without_calendar):
    """Delta Ledger is business news read before/during work; Mind
    Patterns is an evening unwind. Same code path, different hour."""
    session = _FakeScalarSession(None)

    delta = await _next_publish_at(session, _FakeChannelForSchedule("delta_ledger"), Video.scheduled_publish_at)
    mind = await _next_publish_at(session, _FakeChannelForSchedule("mind_patterns"), Video.scheduled_publish_at)

    assert delta.astimezone(PUBLISH_TIMEZONE).hour == PUBLISH_HOUR_LOCAL_BY_SLUG["delta_ledger"] == 7
    assert mind.astimezone(PUBLISH_TIMEZONE).hour == PUBLISH_HOUR_LOCAL_BY_SLUG["mind_patterns"] == 19


@pytest.mark.asyncio
async def test_unknown_channel_falls_back_to_the_default_hour():
    session = _FakeScalarSession(None)

    result = await _next_publish_at(session, _FakeChannelForSchedule("a_new_channel"), Video.scheduled_publish_at)

    assert result.astimezone(PUBLISH_TIMEZONE).hour == DEFAULT_PUBLISH_HOUR_LOCAL


class _FakeChannel:
    youtube_category_id = "27"


class _FakeVideo:
    metadata_titles = [
        {"text": "Loss Aversion: Why Losing $20 Hurts Twice as Much", "rationale": "direct-claim"},
        {"text": "Why Won't Your Brain Take This Fair Bet?", "rationale": "curiosity-question"},
    ]
    metadata_description = "A fair coin bet says you'll break even..."
    metadata_tags = ["psychology", "loss aversion", "Daniel Kahneman"]
    metadata_chapters = [
        {"label": "The coin bet", "start_s": 0.0},
        {"label": "Loss aversion, named", "start_s": 28.3},
        {"label": "The tilted scale", "start_s": 162.8},
    ]
    contains_synthetic_media = True
    shorts_segment = "Would you take a bet where a coin flip either costs you $20 or pays you $20? Most people won't."
    shorts_title = None
    shorts_description = None
    title = "Loss Aversion: Why Losing $20 Hurts Twice as Much"
    youtube_video_id = None


def test_format_chapters_uses_youtubes_auto_chapter_convention():
    text = _format_chapters(_FakeVideo.metadata_chapters)
    lines = text.split("\n")
    assert lines[0] == "0:00 The coin bet"
    assert lines[1] == "0:28 Loss aversion, named"
    assert lines[2] == "2:42 The tilted scale"


def test_format_chapters_uses_hms_past_one_hour():
    chapters = [{"label": "Intro", "start_s": 0.0}, {"label": "Later", "start_s": 3725.0}]
    text = _format_chapters(chapters)
    assert text.split("\n")[1] == "1:02:05 Later"


def test_build_metadata_uses_first_title_variant_and_privacy_defaults():
    metadata = _build_metadata(_FakeVideo(), _FakeChannel(), FAKE_PUBLISH_AT)

    assert metadata["snippet"]["title"] == "Loss Aversion: Why Losing $20 Hurts Twice as Much"
    assert metadata["snippet"]["categoryId"] == _FakeChannel.youtube_category_id
    assert metadata["snippet"]["tags"] == _FakeVideo.metadata_tags
    assert "0:00 The coin bet" in metadata["snippet"]["description"]

    assert metadata["status"]["privacyStatus"] == PRIVACY_STATUS == "private"
    assert metadata["status"]["publishAt"] == FAKE_PUBLISH_AT  # private + publishAt = goes public on its own, no Studio click needed
    assert metadata["status"]["selfDeclaredMadeForKids"] is False
    assert metadata["status"]["containsSyntheticMedia"] is True


def test_build_shorts_metadata_uses_own_segment_without_long_form_link_yet():
    metadata = _build_shorts_metadata(_FakeVideo(), _FakeChannel(), FAKE_PUBLISH_AT)

    assert metadata["snippet"]["description"].startswith(_FakeVideo.shorts_segment)
    assert "Full video:" not in metadata["snippet"]["description"]
    assert metadata["snippet"]["description"].endswith("#Shorts")
    assert "shorts" in metadata["snippet"]["tags"]


def test_build_shorts_metadata_links_to_long_form_once_uploaded():
    video = _FakeVideo()
    video.youtube_video_id = "BtYJfWOGzSY"

    metadata = _build_shorts_metadata(video, _FakeChannel(), FAKE_PUBLISH_AT)

    assert "https://youtube.com/watch?v=BtYJfWOGzSY" in metadata["snippet"]["description"]


def test_build_shorts_metadata_uses_shorts_title_and_description_when_present():
    """metadata_gen writes its own Shorts-specific title/description -
    must never just be the long-form title reused (found live: a Short
    and its long-form video had the identical title, self-competing in
    search) or the raw shorts_segment narration text dumped as prose."""
    video = _FakeVideo()
    video.shorts_title = "Why You Take the $20 Bet (Or Don't)"
    video.shorts_description = "A quick look at why a fair coin flip still feels risky."

    metadata = _build_shorts_metadata(video, _FakeChannel(), FAKE_PUBLISH_AT)

    assert metadata["snippet"]["title"] == "Why You Take the $20 Bet (Or Don't)"
    assert metadata["snippet"]["title"] != video.metadata_titles[0]["text"]
    assert metadata["snippet"]["description"].startswith(video.shorts_description)
    assert video.shorts_segment not in metadata["snippet"]["description"]


# --- Spec 0023: the selected thumbnail variant (AC-9) and photo credits (AC-4) ------------------

import contextlib as _contextlib
import uuid as _uuid
from datetime import datetime as _dt, timezone as _tz

import pytest as _pytest
from types import SimpleNamespace

from services.uploader import generator as _uploader
from shared import youtube_metadata as _ym
from shared.models import VideoState as _VideoState
from tests.test_youtube_metadata import video as _valid_video

_CREDIT = "Thumbnail photo: Jane Doe / Wikimedia Commons, CC BY-SA 4.0 - https://commons.wikimedia.org/wiki/File:X.jpg"


def _variants():
    return [
        {"path": "v/thumbnail-1.jpg", "hook": "Half GONE", "layout": "top_banner", "fallback": False,
         "image_source": "gemini", "credit": None},
        {"path": "v/thumbnail-2.jpg", "hook": "Jane DOE", "layout": "left_block", "fallback": False,
         "image_source": "commons", "credit": _CREDIT},
        {"path": "v/thumbnail-3.jpg", "hook": "$4B GONE", "layout": "split", "fallback": True,
         "image_source": "fallback:number", "credit": None},
    ]


@_pytest.fixture
def youtube(monkeypatch, tmp_path):
    media = tmp_path / "media"
    (media / "v").mkdir(parents=True)
    for n in (1, 2, 3):
        (media / "v" / f"thumbnail-{n}.jpg").write_bytes(f"variant-{n}".encode())
    (media / "v" / "video.mp4").write_bytes(b"long")
    (media / "v" / "short.mp4").write_bytes(b"short")
    monkeypatch.setattr(_uploader, "MEDIA_ROOT", media)
    calls = {"uploads": [], "thumbnails": []}

    class FakeYouTube:
        def __init__(self, channel):
            pass

        async def upload_video(self, data, metadata):
            calls["uploads"].append(metadata)
            return "yt" + str(len(calls["uploads"]))

        async def set_video_thumbnail(self, video_id, data):
            calls["thumbnails"].append((video_id, data))

        async def update_video_localizations(self, *a, **k):
            pass

    async def nothing(*a, **k):
        return None

    async def channel(session, channel_id):
        return SimpleNamespace(id=channel_id, slug="delta_ledger", youtube_category_id="27",
                               youtube_playlist_id=None, shorts_playlist_id=None)

    async def at(*a, **k):
        return _dt(2026, 12, 20, 17, 0, tzinfo=_tz.utc)

    monkeypatch.setattr(_uploader, "YouTubeClient", FakeYouTube)
    async def off(*a, **k):
        return _uploader.OFF  # no topic rules for this video

    monkeypatch.setattr(_uploader, "_topic_concept", off)
    monkeypatch.setattr(_uploader, "_actor_topic", nothing)
    monkeypatch.setattr(_uploader, "_add_to_playlist", nothing)
    monkeypatch.setattr(_uploader, "get_channel", channel)
    monkeypatch.setattr(_uploader, "_next_publish_at", at)
    monkeypatch.setattr(_uploader, "_shorts_publish_at", at)
    return calls


def _wire(monkeypatch, video):
    class Session:
        async def get(self, model, key):
            return video

        def add(self, row):
            pass

        async def commit(self):
            pass

    @_contextlib.asynccontextmanager
    async def get_session():
        yield Session()

    monkeypatch.setattr(_uploader, "get_session", get_session)


def _approved_with_variants(selected):
    v = _valid_video(thumbnail_variants=_variants(), thumbnail_selected=selected,
                     thumbnail_path=f"v/thumbnail-{selected + 1}.jpg", video_path="v/video.mp4",
                     shorts_video_path="v/short.mp4", owner_note=None, sources=None, main_actor=None)
    v.id, v.channel_id, v.state, v.claimed_at = _uuid.uuid4(), _uuid.uuid4(), _VideoState.APPROVED, None
    v.sub_niche, v.uploaded_at, v.scheduled_publish_at = "x", None, None
    v.metadata_validation = {"status": "passed", "hard": [], "warnings": []}
    return v


async def test_the_upload_sets_the_selected_variant(youtube, monkeypatch):
    v = _approved_with_variants(selected=2)
    _wire(monkeypatch, v)
    await _uploader.upload_video_by_id(v.id)
    assert youtube["thumbnails"] == [("yt1", b"variant-3")]


async def test_a_short_gets_no_custom_thumbnail(youtube, monkeypatch):
    v = _approved_with_variants(selected=1)
    _wire(monkeypatch, v)
    await _uploader.upload_shorts_by_id(v.id)
    assert len(youtube["uploads"]) == 1 and youtube["thumbnails"] == []


async def test_the_uploaded_description_carries_every_photo_credit(youtube, monkeypatch):
    v = _approved_with_variants(selected=0)  # the photo is on variant 2, not the selected one (R-5)
    _wire(monkeypatch, v)
    await _uploader.upload_video_by_id(v.id)
    description = youtube["uploads"][0]["snippet"]["description"]
    assert _CREDIT in description
    assert description.count("Thumbnail photo:") == 1
    assert _ym.hard_breaks(v) == []


def test_a_video_without_variants_has_no_credit_line():
    v = _valid_video()
    assert "Thumbnail photo:" not in _ym.long_description(v)
    assert _ym.thumbnail_credits(_valid_video(thumbnail_variants=None)) == []


# --- Spec 0024 (Requirement 8, AC-10): every upload declares English audio -------------------


def test_both_uploads_declare_english_audio():
    long_form = _build_metadata(_FakeVideo(), _FakeChannel(), FAKE_PUBLISH_AT)
    short = _build_shorts_metadata(_FakeVideo(), _FakeChannel(), FAKE_PUBLISH_AT)
    for metadata in (long_form, short):
        assert metadata["snippet"]["defaultAudioLanguage"] == "en"
        assert metadata["snippet"]["defaultLanguage"] == "en"  # unchanged next to it


async def test_a_sub_niche_playlist_from_the_database_comes_before_the_yaml(monkeypatch):
    import contextlib
    from types import SimpleNamespace

    from services.uploader import generator as uploader

    added = []

    class Client:
        async def add_video_to_playlist(self, video_id, playlist_id):
            added.append(playlist_id)

    class Result:
        def __init__(self, value):
            self.value = value

        def scalars(self):
            return self

        def first(self):
            return self.value

    stored = {"money_psychology": "PLstored"}

    class Session:
        async def execute(self, query):
            wanted = query.whereclause.clauses[1].right.value
            return Result(stored.get(wanted))

    @contextlib.asynccontextmanager
    async def get_session():
        yield Session()

    monkeypatch.setattr(uploader, "get_session", get_session)
    monkeypatch.setattr(uploader, "_sub_niche_playlist_ids", lambda slug: {"money_psychology": "PLyaml",
                                                                             "decision_psychology": "PLyaml2"})
    channel = SimpleNamespace(id="ch", slug="mind_patterns", youtube_playlist_id_all_episodes="PLall")
    await uploader._add_to_playlist(Client(), channel, "vid", sub_niche="money_psychology")
    await uploader._add_to_playlist(Client(), channel, "vid", sub_niche="decision_psychology")
    await uploader._add_to_playlist(Client(), channel, "short")  # a Short: "all episodes" only (plan R-13a)
    assert added == ["PLall", "PLstored", "PLall", "PLyaml2", "PLall"]
