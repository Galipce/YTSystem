"""_pick_stock_asset's relevance branch only runs when Pixabay actually
returns candidates, so nothing in the suite executed it.

Threading the channel slug through the relevance check on 2026-09-02 left
`channel.slug` at two call sites inside this function, where `channel` is
not in scope. Import succeeded, the prompt-selection tests passed, and
asset_gen then died with `NameError: name 'channel' is not defined` on
three real jobs - roughly ten minutes of work each - while a video was
being driven to hit a same-day publish slot.

These tests drive the branch with fakes so the path is executed, not just
imported.
"""

import pytest

from services.asset_gen import generator


class _Pixabay:
    """Returns one video candidate, then one image candidate."""

    def __init__(self, videos=None, images=None):
        self._videos = videos if videos is not None else []
        self._images = images if images is not None else []
        self.pages: list[int] = []

    def __init_subclass__(cls, **kw):
        return super().__init_subclass__(**kw)

    async def search_videos(self, query, per_page=3, page=1):
        self.pages.append(page)
        return self._videos if page == 1 else []

    async def search_images(self, query, per_page=3, page=1):
        self.pages.append(page)
        return self._images if page == 1 else []


VIDEO_HIT = {
    "id": 1,
    "pageURL": "https://pixabay.com/v/1",
    "videos": {"medium": {"url": "https://cdn/v1.mp4", "thumbnail": "https://cdn/v1.jpg"}},
}
IMAGE_HIT = {"id": 2, "pageURL": "https://pixabay.com/i/2", "largeImageURL": "https://cdn/i2.jpg"}


@pytest.fixture(autouse=True)
def relevance_on(monkeypatch):
    """These tests are about what the relevance branch does, so they pin
    the lever on regardless of what the deployed default happens to be.

    The default itself flipped to skip-on 2026-09-07, once the only
    vision model this check can reach was measured at coin-flip accuracy
    - see shared/config.py. The one test below that exercises the lever
    being on sets it for itself."""
    monkeypatch.setattr("shared.config.settings.asset_gen_skip_relevance", False)


@pytest.fixture
def downloads(monkeypatch):
    async def fake_download(url):
        return b"\xff\xd8\xff" + b"x" * 64      # a JPEG magic-byte prefix

    monkeypatch.setattr(generator, "_safe_download", fake_download)
    monkeypatch.setattr(generator, "_download", fake_download)


@pytest.fixture
def accepts_everything(monkeypatch):
    seen: list[str] = []

    async def check(llm, frame_bytes, narration, slug):
        seen.append(slug)
        return True, "matches"

    monkeypatch.setattr(generator, "_safe_check_relevance", check)
    return seen


@pytest.mark.asyncio
async def test_the_relevance_branch_runs_and_gets_the_channel_slug(downloads, accepts_everything):
    """The exact path that raised NameError in production."""
    pick = await generator._pick_stock_asset(
        _Pixabay(videos=[VIDEO_HIT]), llm=None,
        query="data center", narration="a line of narration", slug="delta_ledger",
    )

    assert pick is not None
    source, data, hit = pick
    assert source == "pixabay_video"
    assert hit["id"] == 1
    assert accepts_everything == ["delta_ledger"], "the bar is judged per channel"


@pytest.mark.asyncio
async def test_images_are_tried_when_no_video_passes(downloads, monkeypatch):
    seen: list[str] = []

    async def only_images_pass(llm, frame_bytes, narration, slug):
        seen.append(slug)
        return len(seen) > 1, "second candidate"

    monkeypatch.setattr(generator, "_safe_check_relevance", only_images_pass)

    pick = await generator._pick_stock_asset(
        _Pixabay(videos=[VIDEO_HIT], images=[IMAGE_HIT]), llm=None,
        query="q", narration="n", slug="mind_patterns",
    )

    assert pick is not None
    assert pick[0] == "pixabay_image"
    assert set(seen) == {"mind_patterns"}


@pytest.mark.asyncio
async def test_nothing_passing_falls_back_to_ai(downloads, monkeypatch):
    async def rejects(llm, frame_bytes, narration, slug):
        return False, "no"

    monkeypatch.setattr(generator, "_safe_check_relevance", rejects)

    assert await generator._pick_stock_asset(
        _Pixabay(videos=[VIDEO_HIT], images=[IMAGE_HIT]), llm=None,
        query="q", narration="n", slug="mind_patterns",
    ) is None


@pytest.mark.asyncio
async def test_an_empty_query_never_searches(downloads):
    assert await generator._pick_stock_asset(
        _Pixabay(videos=[VIDEO_HIT]), llm=None, query="   ", narration="n", slug="x",
    ) is None


@pytest.mark.asyncio
async def test_last_resort_skips_the_check_but_still_takes_a_slug(downloads, monkeypatch):
    """require_relevance=False is the path used once AI generation has
    itself failed - it must not need a relevance call, and must still
    accept the slug positionally."""
    async def explode(*args, **kwargs):
        raise AssertionError("relevance must not be consulted here")

    monkeypatch.setattr(generator, "_safe_check_relevance", explode)

    pick = await generator._pick_stock_asset(
        _Pixabay(videos=[VIDEO_HIT]), llm=None, query="q", narration="n",
        slug="delta_ledger", require_relevance=False,
    )

    assert pick is not None and pick[0] == "pixabay_video"


@pytest.mark.asyncio
async def test_skip_relevance_accepts_stock_without_calling_vision(downloads, monkeypatch):
    """The ops lever for 2026-09-02, when every vision provider was down
    or crawling: the 11b returned prose, the 90b 502'd, both OpenRouter
    entries 402'd, and direct NVIDIA took 45-170s a call. Scenes hit ~12
    minutes each - 6-9 hours per video against a 3h job_timeout, so
    nothing shipped.

    Accepting stock unverified is the same degradation the circuit
    breaker already performs; rejecting it all instead would push
    ai_visual_ratio to ~1.0 and fail quality_gate."""
    async def explode(*args, **kwargs):
        raise AssertionError("vision must not be called when the check is off")

    monkeypatch.setattr(generator, "_safe_check_relevance", explode)
    monkeypatch.setattr("shared.config.settings.asset_gen_skip_relevance", True)

    pick = await generator._pick_stock_asset(
        _Pixabay(videos=[VIDEO_HIT]), llm=None, query="q", narration="n", slug="delta_ledger",
    )

    assert pick is not None, "real stock still gets used - that is the point"
    assert pick[0] == "pixabay_video"


@pytest.mark.asyncio
async def test_the_check_runs_again_once_the_lever_is_off(downloads, accepts_everything, monkeypatch):
    """The lever must be a switch, not a one-way door."""
    monkeypatch.setattr("shared.config.settings.asset_gen_skip_relevance", False)

    await generator._pick_stock_asset(
        _Pixabay(videos=[VIDEO_HIT]), llm=None, query="q", narration="n", slug="mind_patterns",
    )

    assert accepts_everything == ["mind_patterns"]


@pytest.mark.asyncio
async def test_a_first_run_starts_at_the_first_page(downloads, accepts_everything):
    """A first run must not skip past the best-matching results."""
    pixabay = _Pixabay(videos=[VIDEO_HIT])

    await generator._pick_stock_asset(pixabay, llm=None, query="q", narration="n", slug="x")

    assert pixabay.pages[0] == 1


@pytest.mark.asyncio
async def test_more_than_one_page_is_read(downloads, accepts_everything):
    """Six candidates from one page was shallow enough that a scene could
    fail for lack of searching rather than lack of matching footage."""
    from services.asset_gen.generator import STOCK_PAGES_PER_QUERY

    pixabay = _Pixabay(videos=[VIDEO_HIT])

    await generator._pick_stock_asset(pixabay, llm=None, query="q", narration="n", slug="x")

    assert pixabay.pages[:STOCK_PAGES_PER_QUERY] == list(range(1, STOCK_PAGES_PER_QUERY + 1))


@pytest.mark.asyncio
async def test_a_retry_starts_further_in(downloads, accepts_everything):
    """What makes a re-source look at footage it has not already
    rejected."""
    pixabay = _Pixabay(videos=[VIDEO_HIT], images=[IMAGE_HIT])

    await generator._pick_stock_asset(
        pixabay, llm=None, query="q", narration="n", slug="x", page=2
    )

    assert min(pixabay.pages) == 2, "never re-reads the page it just rejected"
