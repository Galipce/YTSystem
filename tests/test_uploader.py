from services.uploader.generator import CATEGORY_ID, PRIVACY_STATUS, _build_metadata, _format_chapters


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

    assert metadata["status"]["privacyStatus"] == PRIVACY_STATUS == "unlisted"
    assert metadata["status"]["selfDeclaredMadeForKids"] is False
    assert metadata["status"]["containsSyntheticMedia"] is True
