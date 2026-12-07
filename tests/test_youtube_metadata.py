"""Spec 0008, AC-1 / AC-2: YouTube's hard limits and the channel rules,
each at its boundary, on the text YouTube would receive."""

from types import SimpleNamespace

import pytest

from shared import youtube_metadata as ym

DESCRIPTION = ("why you procrastinate on things you love explained by research. "
               "More text here. #psychology #procrastination #mindpatterns")
TAGS = [f"tag{i}" for i in range(12)]


def video(**over):
    base = dict(
        title="Working title",
        metadata_titles=[{"text": "Why You Procrastinate — Present Bias", "rationale": "", "keyword": "why you procrastinate"},
                         {"text": "Why You Put Off What You Love", "rationale": "", "keyword": "why you procrastinate"}],
        metadata_description=DESCRIPTION,
        metadata_tags=list(TAGS),
        metadata_chapters=[{"label": "Start", "start_s": 0.0}, {"label": "Middle", "start_s": 60.0}],
        shorts_title="The procrastination trap in 30 seconds",
        shorts_description="Why we delay. #shorts",
        shorts_segment="spoken text",
        youtube_video_id=None,
        localizations={"de": {"title": "Warum du aufschiebst", "description": "Text"}},
    )
    base.update(over)
    return SimpleNamespace(**base)


def hard(v):
    return [str(b) for b in ym.hard_breaks(v)]


def warn(v):
    return [str(b) for b in ym.channel_warnings(v)]


def test_a_valid_video_passes():
    assert hard(video()) == [] and warn(video()) == []
    assert ym.validate(video())["status"] == "passed"


# --- AC-1: hard limits ---------------------------------------------------------

@pytest.mark.parametrize("length, breaks", [(100, False), (101, True)])
def test_title_100_characters(length, breaks):
    v = video(metadata_titles=[{"text": "a" * length, "keyword": "a"}, {"text": "b", "keyword": "b"}])
    assert any(b.startswith("title_variants[0].text:") for b in hard(v)) is breaks


@pytest.mark.parametrize("field", ["shorts_title"])
@pytest.mark.parametrize("length, breaks", [(100, False), (101, True)])
def test_short_title_100_characters(field, length, breaks):
    v = video(shorts_title="s" * length)
    assert any(b.startswith("shorts_title:") for b in hard(v)) is breaks


@pytest.mark.parametrize("length, breaks", [(100, False), (101, True)])
def test_localized_title_100_characters(length, breaks):
    v = video(localizations={"fr": {"title": "é" * length, "description": "x"}})
    assert any(b.startswith("localizations.fr.title:") for b in hard(v)) is breaks


def _description_of_bytes(total: int, v) -> str:
    """A description whose FINAL long text (with the chapter lines) is `total` bytes, multi-byte heavy."""
    tail = len(f"\n\n{ym.chapter_lines(v.metadata_chapters)}".encode())
    body = total - tail
    return "ş" * (body // 2) + "a" * (body % 2)


@pytest.mark.parametrize("total, breaks", [(5000, False), (5001, True)])
def test_description_5000_bytes_after_the_chapters(total, breaks):
    v = video()
    v.metadata_description = _description_of_bytes(total, v)
    assert len(ym.long_description(v).encode()) == total
    assert any(b.startswith(f"description: {total} > 5000 bytes") for b in hard(v)) is breaks


@pytest.mark.parametrize("total, breaks", [(5000, False), (5001, True)])
def test_short_description_5000_bytes_with_its_footer(total, breaks):
    v = video()
    footer = len(ym.short_description(SimpleNamespace(shorts_description="", shorts_segment="", youtube_video_id=None),
                                      ym.PLACEHOLDER_VIDEO_ID).encode())
    v.shorts_description = "ü" * ((total - footer) // 2) + "a" * ((total - footer) % 2)
    assert len(ym.short_description(v, ym.PLACEHOLDER_VIDEO_ID).encode()) == total
    assert any(b.startswith(f"shorts_description: {total} > 5000 bytes") for b in hard(v)) is breaks


@pytest.mark.parametrize("total, breaks", [(5000, False), (5001, True)])
def test_localized_description_5000_bytes(total, breaks):
    v = video(localizations={"ja": {"title": "t", "description": "あ" * (total // 3) + "a" * (total % 3)}})
    assert any(b.startswith(f"localizations.ja.description: {total} > 5000") for b in hard(v)) is breaks


def test_tags_are_counted_like_youtube():
    assert ym.tags_length(["ab", "c d"]) == 2 + (3 + 2) + 1
    assert ym.tags_length([]) == 0


@pytest.mark.parametrize("total, breaks", [(500, False), (501, True)])
def test_tags_500_characters_with_quoted_tags(total, breaks):
    # 9 quoted tags of 48 characters (+2 quotes each) and the commas, then one plain tag to the total.
    quoted = ["word " + "x" * 43 for _ in range(9)]
    used = ym.tags_length(quoted) + 1
    tags = quoted + ["y" * (total - used)]
    assert ym.tags_length(tags) == total
    v = video(metadata_tags=tags)
    assert any(b.startswith(f"tags: {total} > 500") for b in hard(v)) is breaks


@pytest.mark.parametrize("char", ["<", ">"])
@pytest.mark.parametrize("field", ["title", "description", "shorts_title", "shorts_description", "localized"])
def test_angle_brackets_are_refused_everywhere(char, field):
    v = video()
    if field == "title":
        v.metadata_titles[1]["text"] = f"a {char} b"
        name = "title_variants[1].text"
    elif field == "description":
        v.metadata_description += char
        name = "description"
    elif field == "shorts_title":
        v.shorts_title = f"a{char}"
        name = "shorts_title"
    elif field == "shorts_description":
        v.shorts_description = f"a{char}"
        name = "shorts_description"
    else:
        v.localizations = {"de": {"title": f"t{char}", "description": "d"}}
        name = "localizations.de.title"
    assert f'{name}: contains "{char}"' in hard(v)


def test_blocked_status_lists_every_break():
    v = video(shorts_title="s" * 101, metadata_description=DESCRIPTION + "<")
    result = ym.validate(v)
    assert result["status"] == "blocked"
    assert 'description: contains "<"' in result["hard"]
    assert "shorts_title: 101 > 100 characters" in result["hard"]


# --- AC-2: channel rules ---------------------------------------------------------

@pytest.mark.parametrize("length, warns", [(60, False), (61, True)])
def test_title_60_characters(length, warns):
    v = video()
    v.metadata_titles[0]["text"] = "why you procrastinate " + "a" * (length - 22)
    assert len(v.metadata_titles[0]["text"]) == length
    assert any(w.startswith("title_variants[0].text:") for w in warn(v)) is warns


@pytest.mark.parametrize("length, warns", [(60, False), (61, True)])
def test_short_title_60_characters(length, warns):
    assert any(w.startswith("shorts_title:") and "characters" in w
               for w in warn(video(shorts_title="s" * length))) is warns


@pytest.mark.parametrize("count, warns", [(9, True), (10, False), (15, False), (16, True)])
def test_10_to_15_tags(count, warns):
    v = video(metadata_tags=[f"t{i}" for i in range(count)])
    assert any(w.startswith(f"tags: {count} tags") for w in warn(v)) is warns


@pytest.mark.parametrize("count, warns", [(1, True), (2, False), (3, True)])
def test_exactly_two_variants(count, warns):
    v = video(metadata_titles=[{"text": f"why you procrastinate {i}", "keyword": "why you procrastinate"} for i in range(count)])
    assert any(w.startswith("title_variants: ") for w in warn(v)) is warns


@pytest.mark.parametrize("position, warns", [(200 - len("why you procrastinate"), False), (201 - len("why you procrastinate"), True)])
def test_keyword_within_the_first_200_characters(position, warns):
    v = video(metadata_description="x" * position + "Why You Procrastinate" + " rest #a #b #c")
    assert any('"why you procrastinate" not within the first 200' in w for w in warn(v)) is warns


def test_an_empty_keyword_is_reported():
    v = video()
    v.metadata_titles[1]["keyword"] = ""
    assert "title_variants[1].keyword: no search keyword" in warn(v)


@pytest.mark.parametrize("count, warns", [(2, True), (3, False), (5, False), (6, True)])
def test_3_to_5_hashtags(count, warns):
    tags = " ".join(f"#h{i}" for i in range(count))
    v = video(metadata_description=f"why you procrastinate and more. {tags} not#this")
    assert any(w.startswith(f"description: {count} hashtags") for w in warn(v)) is warns


def test_the_short_title_must_differ_from_the_long_title():
    v = video(shorts_title="why you procrastinate — present bias")  # same text, other case
    assert "shorts_title: same as the long title" in warn(v)
    v = video(shorts_title=None)  # falls back to the long title
    assert "shorts_title: same as the long title" in warn(v)


def test_channel_rules_only_warn():
    v = video(metadata_tags=["one"])
    result = ym.validate(v)
    assert result["status"] == "warnings" and result["hard"] == []


def test_the_uploader_view_leaves_translations_out():
    v = video(localizations={"fr": {"title": "é" * 101, "description": "x"}})
    assert any(b.startswith("localizations.fr.title:") for b in hard(v))
    assert ym.hard_breaks(v, include_localizations=False) == []


@pytest.mark.parametrize("short_total, breaks", [(500, False), (501, True)])
def test_short_tags_500_characters(short_total, breaks):
    # VERIFY r1, G-1: the Short sends the first 10 tags + "shorts" (",shorts" = 7 more),
    # so long tags that pass at 493-494 can still break the Short.
    long_total = short_total - 7
    tags = ["x" * 48] * 9
    tags.append("y" * (long_total - ym.tags_length(tags) - 1))
    assert ym.tags_length(tags) == long_total and long_total <= 500
    v = video(metadata_tags=tags)
    assert ym.tags_length(ym.short_tags(v)) == short_total
    assert not any(b.startswith("tags:") for b in hard(v))
    assert any(b.startswith("shorts_tags:") for b in hard(v)) is breaks
