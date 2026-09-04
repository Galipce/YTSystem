"""Kie.ai can report success and return no URLs at all.

Seen live 2026-09-04: the caller indexes [0] on the result, so this
surfaced from asset_gen as "'NoneType' object is not subscriptable" - a
message naming neither Kie.ai nor the empty result. The scene then fell
back to unverified stock with nobody able to tell why.
"""

import pytest

from shared.kie_client import KieClient, KieTaskFailed


class _Resp:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


def _client(monkeypatch, result_json):
    client = KieClient.__new__(KieClient)

    class _HTTP:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url, params=None, headers=None):
            return _Resp({"data": {"state": "success", "resultJson": result_json}})

    monkeypatch.setattr("shared.kie_client.httpx.AsyncClient", lambda **kw: _HTTP())

    async def headers(self):
        return {}

    monkeypatch.setattr(KieClient, "_headers", headers)
    return client


@pytest.mark.asyncio
async def test_success_with_null_urls_raises_a_named_error(monkeypatch):
    client = _client(monkeypatch, '{"resultUrls": null}')

    with pytest.raises(KieTaskFailed, match="no result URLs"):
        await client.wait_for_result("task-1")


@pytest.mark.asyncio
async def test_success_with_an_empty_list_raises_too(monkeypatch):
    client = _client(monkeypatch, '{"resultUrls": []}')

    with pytest.raises(KieTaskFailed, match="no result URLs"):
        await client.wait_for_result("task-1")


@pytest.mark.asyncio
async def test_a_real_result_still_comes_back(monkeypatch):
    client = _client(monkeypatch, '{"resultUrls": ["https://cdn/img.png"]}')

    assert await client.wait_for_result("task-1") == ["https://cdn/img.png"]


@pytest.mark.asyncio
async def test_a_null_data_body_on_task_creation_is_named(monkeypatch):
    """Seen live 2026-09-04: a 200 with "data": null from the create call.
    Indexing it straight away raised "'NoneType' object is not
    subscriptable" - naming neither Kie.ai nor the empty body - and killed
    the whole job, discarding every scene already built."""
    client = KieClient.__new__(KieClient)
    client._api_key = "k"

    class _R:
        text = '{"data": null}'

        def raise_for_status(self):
            return None

        def json(self):
            return {"data": None}

    class _HTTP:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, json=None, headers=None):
            return _R()

    monkeypatch.setattr("shared.kie_client.httpx.AsyncClient", lambda **kw: _HTTP())

    async def headers(self):
        return {}

    monkeypatch.setattr(KieClient, "_headers", headers)

    with pytest.raises(KieTaskFailed, match="no task id"):
        await client.create_image_task("a prompt")
