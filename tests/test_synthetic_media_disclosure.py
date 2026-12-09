"""Spec 0006 (B-13): YouTube's AI disclosure (BR-6) cannot silently switch off.

Every video this system makes has a synthetic voice. metadata_gen records
that on the video, and the uploader declares it on BOTH uploads - the long
video and its Short - whatever the recorded flag holds.
"""

import contextlib
import typing
import uuid
from types import SimpleNamespace

import pytest

from services.metadata_gen import generator as metadata_gen
from services.uploader.generator import PRIVACY_STATUS, _build_metadata, _build_shorts_metadata
from shared.config import Settings, settings
from shared.models import VideoState
from tests.test_uploader import FAKE_PUBLISH_AT, _FakeChannel, _FakeVideo

TEXT_PROVIDERS = typing.get_args(Settings.model_fields["text_provider"].annotation)
TTS_PROVIDERS = typing.get_args(Settings.model_fields["tts_provider"].annotation)

LLM_ANSWER = {
    "title_variants": [{"text": "Why Losing Hurts Twice", "rationale": "direct-claim"}],
    "description": "A fair coin bet says you'll break even.",
    "tags": ["psychology", "loss aversion"],
    "chapters": [{"scene_index": 0, "label": "The bet"}, {"scene_index": 1, "label": "The scale"}],
    "shorts_title": "The coin bet nobody takes",
    "shorts_description": "Why a fair bet feels unfair.",
}


class _FakeSession:
    def __init__(self, video):
        self.video = video
        self.added = []
        self.committed = False

    async def get(self, model, video_id):
        assert video_id == self.video.id
        return self.video

    def add(self, row):
        self.added.append(row)

    async def commit(self):
        self.committed = True


def _assembled_video():
    return SimpleNamespace(
        id=uuid.uuid4(),
        channel_id=uuid.uuid4(),
        assets_manifest={"scenes": [{"audio": "a.mp3", "narration": "one"}, {"audio": "b.mp3", "narration": "two"}]},
        title="Loss aversion",
        sub_niche="behavioral economics",
        concept_anchor="loss aversion",
        brief="A short brief.",
        shorts_segment="Would you take the bet?",
        contains_synthetic_media=None,
        state=VideoState.ASSEMBLED,
        claimed_at=None,
    )


def _wire(monkeypatch, session):
    @contextlib.asynccontextmanager
    async def get_session():
        yield session

    async def claim_oldest_video(_session, *conditions):
        return session.video.id

    async def get_channel(_session, channel_id):
        return SimpleNamespace(slug="mind_patterns", niche="psychology")

    async def scene_start_times(video_dir, scenes):
        return [0.0, 30.0]

    async def ffprobe_duration(path):
        return 30.0

    async def candidates(*args):
        return ""

    async def no_localizations(llm, title, description):
        return None

    async def no_trigger(channel_id):
        return None

    class FakeLLM:
        async def generate_json(self, **kwargs):
            return LLM_ANSWER

    monkeypatch.setattr(metadata_gen, "get_session", get_session)
    monkeypatch.setattr(metadata_gen, "claim_oldest_video", claim_oldest_video)
    monkeypatch.setattr(metadata_gen, "get_channel", get_channel)
    monkeypatch.setattr(metadata_gen, "_scene_start_times", scene_start_times)
    monkeypatch.setattr(metadata_gen, "_ffprobe_duration", ffprobe_duration)
    monkeypatch.setattr(metadata_gen, "_video_specific_candidates", candidates)
    monkeypatch.setattr(metadata_gen, "_recent_query_candidates", candidates)
    monkeypatch.setattr(metadata_gen, "_generate_localizations", no_localizations)
    monkeypatch.setattr(metadata_gen, "trigger_idea_gen_if_room", no_trigger)
    monkeypatch.setattr(metadata_gen, "LLMClient", FakeLLM)
    # Spec 0013 (plan 0013, A-2): tests built on this harness pin the spec 0008/0011
    # mechanics, not the topic rules - the channel answers "no concept list". The topic
    # rules have their own harness in tests/test_concept_policy_metadata.py.
    monkeypatch.setattr(metadata_gen, "load_concepts", lambda slug: None)


@pytest.mark.parametrize("tts_provider", TTS_PROVIDERS)
@pytest.mark.parametrize("text_provider", TEXT_PROVIDERS)
async def test_metadata_gen_sets_the_disclosure_for_every_provider(monkeypatch, text_provider, tts_provider):
    # CB-1: taken from the settings' own Literal types, so a new provider joins this test by itself.
    monkeypatch.setattr(settings, "text_provider", text_provider)
    monkeypatch.setattr(settings, "tts_provider", tts_provider)
    video = _assembled_video()
    session = _FakeSession(video)
    _wire(monkeypatch, session)

    assert await metadata_gen.run_metadata_gen() == str(video.id)

    assert video.contains_synthetic_media is True
    # PB-1: the rest of the run is unchanged - review, not upload, comes next.
    assert video.state == VideoState.PENDING_REVIEW
    assert session.committed
    assert video.metadata_titles == LLM_ANSWER["title_variants"]
    assert video.metadata_description == LLM_ANSWER["description"]
    assert video.metadata_tags == LLM_ANSWER["tags"]
    assert video.metadata_chapters == [{"label": "The bet", "start_s": 0.0}, {"label": "The scale", "start_s": 30.0}]
    assert video.shorts_title == LLM_ANSWER["shorts_title"]
    assert video.shorts_description == LLM_ANSWER["shorts_description"]


def _video_with_flag(flag):
    video = _FakeVideo()
    video.contains_synthetic_media = flag
    return video


@pytest.mark.parametrize("flag", [True, False, None])
def test_long_upload_always_declares_synthetic_media(flag):
    # CB-2 + PB-2: only the disclosure is forced; every other field matches the flagged video.
    metadata = _build_metadata(_video_with_flag(flag), _FakeChannel(), FAKE_PUBLISH_AT)
    reference = _build_metadata(_video_with_flag(True), _FakeChannel(), FAKE_PUBLISH_AT)

    assert metadata["status"]["containsSyntheticMedia"] is True
    assert metadata == reference


@pytest.mark.parametrize("flag", [True, False, None])
def test_short_upload_always_declares_synthetic_media(flag):
    # CB-3 + PB-2
    metadata = _build_shorts_metadata(_video_with_flag(flag), _FakeChannel(), FAKE_PUBLISH_AT)
    reference = _build_shorts_metadata(_video_with_flag(True), _FakeChannel(), FAKE_PUBLISH_AT)

    assert metadata["status"]["containsSyntheticMedia"] is True
    assert metadata == reference


# PB-2 pinned literally (VERIFY round 1, GAP-1): `metadata == reference`
# above only shows the flag does not leak into other fields - both sides come
# from the same builder. These fix every other field's value as it is today.
# A category other than the default 27, so a hardcoded "27" is caught too.

class _OtherCategoryChannel(_FakeChannel):
    youtube_category_id = "22"


@pytest.mark.parametrize("flag", [True, False, None])
def test_long_upload_keeps_its_other_fields(flag):
    metadata = _build_metadata(_video_with_flag(flag), _OtherCategoryChannel(), FAKE_PUBLISH_AT)

    assert metadata["status"] == {
        "privacyStatus": "private",
        "publishAt": FAKE_PUBLISH_AT,
        "selfDeclaredMadeForKids": False,
        "containsSyntheticMedia": True,
    }
    assert metadata["snippet"]["categoryId"] == "22"
    assert metadata["snippet"]["defaultLanguage"] == "en"
    assert PRIVACY_STATUS == "private"


@pytest.mark.parametrize("flag", [True, False, None])
def test_short_upload_keeps_its_other_fields(flag):
    metadata = _build_shorts_metadata(_video_with_flag(flag), _OtherCategoryChannel(), FAKE_PUBLISH_AT)

    assert metadata["status"] == {
        "privacyStatus": "private",
        "publishAt": FAKE_PUBLISH_AT,
        "selfDeclaredMadeForKids": False,
        "containsSyntheticMedia": True,
    }
    assert metadata["snippet"]["categoryId"] == "22"
    assert metadata["snippet"]["defaultLanguage"] == "en"
