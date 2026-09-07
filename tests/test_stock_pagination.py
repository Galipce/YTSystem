"""A retry that re-picks what it is retrying is theatre.

Pixabay returns the same top results for the same query every time, and a
re-source asks the model for fresh queries over the *same* narration - so
the wording barely moves and the search hands back the footage the
coherence check just rejected. Seen on 2026-09-04: a video came back from
the gate with "frames are generic and unrelated", went for re-sourcing,
and had nothing to make it pick differently.
"""

import inspect

import pytest

from services.asset_gen import generator
from shared.pixabay_client import PixabayClient


def test_the_client_can_ask_for_a_later_page():
    for name in ("search_images", "search_videos"):
        sig = inspect.signature(getattr(PixabayClient, name))
        assert "page" in sig.parameters
        assert sig.parameters["page"].default == 1


def test_the_page_reaches_the_request():
    source = inspect.getsource(PixabayClient.search_videos)

    assert '"page": page' in source


def test_the_picker_passes_the_page_through():
    """Both media types are searched from the same starting page, and the
    helper walks forward from it."""
    source = inspect.getsource(generator._pick_stock_asset)

    assert "page=first_page + offset" in source
    assert source.count("_hits(pixabay.search_videos, page)") == 1
    assert source.count("_hits(pixabay.search_images, page)") == 1


def test_a_first_run_reads_the_first_page():
    source = inspect.getsource(generator.run_asset_gen)

    assert "stock_page = attempt + 1" in source


def test_the_attempt_is_counted_from_the_retry_history():
    """No new column: the count comes from the same transitions the
    quality gate writes, so it stays visible in the video's history."""
    source = inspect.getsource(generator.run_asset_gen)

    assert 'reason.like("coherence retry%")' in source


def test_both_stock_calls_use_the_computed_page():
    """The last-resort call re-searches too; leaving it on page 1 would
    hand back the rejected footage exactly when the checks are off."""
    source = inspect.getsource(generator.run_asset_gen)

    assert source.count("page=stock_page") == 2


@pytest.mark.asyncio
async def test_a_later_page_is_actually_requested(monkeypatch):
    captured = {}

    class _Resp:
        def raise_for_status(self):
            return None

        def json(self):
            return {"hits": []}

    class _HTTP:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url, params=None):
            captured.update(params or {})
            return _Resp()

    monkeypatch.setattr("shared.pixabay_client.httpx.AsyncClient", lambda **kw: _HTTP())
    client = PixabayClient.__new__(PixabayClient)
    client._api_key = "k"

    await client.search_videos("server room", per_page=3, page=3)

    assert captured["page"] == 3
    assert captured["per_page"] == 3
