from services.uploader.generator import (
    CATEGORY_ID,
    PRIVACY_STATUS,
    _build_metadata,
    _build_shorts_metadata,
    _format_chapters,
)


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
    metadata = _build_metadata(_FakeVideo())

    assert metadata["snippet"]["title"] == "Loss Aversion: Why Losing $20 Hurts Twice as Much"
    assert metadata["snippet"]["categoryId"] == CATEGORY_ID
    assert metadata["snippet"]["tags"] == _FakeVideo.metadata_tags
    assert "0:00 The coin bet" in metadata["snippet"]["description"]

    assert metadata["status"]["privacyStatus"] == PRIVACY_STATUS == "private"
    assert "publishAt" in metadata["status"]  # private + publishAt = goes public on its own, no Studio click needed
    assert metadata["status"]["selfDeclaredMadeForKids"] is False
    assert metadata["status"]["containsSyntheticMedia"] is True


def test_build_shorts_metadata_uses_own_segment_without_long_form_link_yet():
    metadata = _build_shorts_metadata(_FakeVideo())

    assert metadata["snippet"]["description"].startswith(_FakeVideo.shorts_segment)
    assert "Full video:" not in metadata["snippet"]["description"]
    assert metadata["snippet"]["description"].endswith("#Shorts")
    assert "shorts" in metadata["snippet"]["tags"]


def test_build_shorts_metadata_links_to_long_form_once_uploaded():
    video = _FakeVideo()
    video.youtube_video_id = "BtYJfWOGzSY"

    metadata = _build_shorts_metadata(video)

    assert "https://youtube.com/watch?v=BtYJfWOGzSY" in metadata["snippet"]["description"]


def test_build_shorts_metadata_uses_shorts_title_and_description_when_present():
    """metadata_gen writes its own Shorts-specific title/description -
    must never just be the long-form title reused (found live: a Short
    and its long-form video had the identical title, self-competing in
    search) or the raw shorts_segment narration text dumped as prose."""
    video = _FakeVideo()
    video.shorts_title = "Why You Take the $20 Bet (Or Don't)"
    video.shorts_description = "A quick look at why a fair coin flip still feels risky."

    metadata = _build_shorts_metadata(video)

    assert metadata["snippet"]["title"] == "Why You Take the $20 Bet (Or Don't)"
    assert metadata["snippet"]["title"] != video.metadata_titles[0]["text"]
    assert metadata["snippet"]["description"].startswith(video.shorts_description)
    assert video.shorts_segment not in metadata["snippet"]["description"]
