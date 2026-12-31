"""Spec 0024 (Requirements 2-3, AC-3, AC-3b) - a term counts as searched when one of YouTube's
suggestions equals it or starts with it, letter case ignored; a source that does not answer is
"not checked", never a failed attempt. Hermetic: the suggestion source is a fake or a mock
transport - no request leaves the test."""

import httpx
import pytest

from shared import search_demand as sd


@pytest.mark.parametrize(
    "term, suggestions, searched",
    [
        ("tsmc arizona", ["tsmc arizona", "tsmc arizona fab"], True),  # exact
        ("tsmc arizona", ["tsmc arizona plant update"], True),  # prefix
        ("Temporal Discounting", ["temporal discounting explained"], True),  # case only
        ("tsmc arizona", ["arizona tsmc", "tsmc news"], False),  # miss: the term is not at the start
        ("strange situation", [], False),  # no suggestion at all
        ("", ["anything"], False),  # no term
        ("  xeon  ", ["XEON 6 review"], True),  # whitespace around the term ignored
    ],
)
def test_is_searched(term, suggestions, searched):
    assert sd.is_searched(term, suggestions) is searched


async def test_check_found_and_not_found():
    async def fake(term):
        return ["xeon 6", "xeon vs epyc"]

    assert await sd.check("Xeon", fetch=fake) == sd.FOUND
    assert await sd.check("nvidia blackwell", fetch=fake) == sd.NOT_FOUND


@pytest.mark.parametrize("error", [httpx.ConnectTimeout("timed out"), httpx.ConnectError("refused"),
                                   sd.SuggestionsUnavailable("403 refusal")])
async def test_a_source_that_does_not_answer_is_not_checked(error):
    async def fake(term):
        raise error

    assert await sd.check("xeon", fetch=fake) == sd.NOT_CHECKED


@pytest.mark.parametrize(
    "status, body, outcome",
    [
        (200, '["xeon", ["xeon 6", "xeon w"]]', ["xeon 6", "xeon w"]),
        (403, "forbidden", sd.SuggestionsUnavailable),  # refusal
        (429, "slow down", sd.SuggestionsUnavailable),
        (200, "<html>not json</html>", sd.SuggestionsUnavailable),
        (200, '{"unexpected": true}', sd.SuggestionsUnavailable),
    ],
)
async def test_fetch_suggestions_reads_the_free_endpoint(monkeypatch, status, body, outcome):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(status, text=body)

    real = httpx.AsyncClient

    def client(*a, **k):
        k["transport"] = httpx.MockTransport(handler)
        return real(*a, **k)

    monkeypatch.setattr(sd.httpx, "AsyncClient", client)
    if outcome is sd.SuggestionsUnavailable:
        with pytest.raises(sd.SuggestionsUnavailable):
            await sd.fetch_suggestions("xeon")
    else:
        assert await sd.fetch_suggestions("xeon") == outcome
    url = seen[0].url
    assert url.host == "suggestqueries.google.com" and url.params["ds"] == "yt" and url.params["q"] == "xeon"
