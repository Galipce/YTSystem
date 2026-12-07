"""Spec 0008, AC-7: the channel audit is a read-only checklist from YouTube's
own answers - exactly two read calls, at most 10 quota units, no write,
no credential printed."""

import contextlib
import uuid
from types import SimpleNamespace

import httpx

from scripts import audit_channel
from shared import youtube_client
from shared.models import Channel
from tests.test_channel_setup import _FakeRedis

SECRETS = ("cid-FAKE-1", "cs-FAKE-2", "rt-FAKE-3", "at-FAKE-4")

CHANNEL_ANSWER = {"items": [{
    "id": "UC8X",
    "snippet": {"title": "Mind Patterns", "customUrl": "@mindpatternspsych", "country": "TR",
                "defaultLanguage": "en", "description": "Hook line.\n\nMore."},
    "brandingSettings": {"channel": {"keywords": "psychology \"human behavior\""},
                         "image": {"bannerExternalUrl": "https://yt3/banner"}},
    "status": {"privacyStatus": "public", "madeForKids": False, "selfDeclaredMadeForKids": False,
               "longUploadsStatus": "allowed"},
}]}


def _wire(monkeypatch, playlists_found):
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": SECRETS[3], "expires_in": 3600})
        if request.url.path.endswith("/channels"):
            return httpx.Response(200, json=CHANNEL_ANSWER)
        ids = request.url.params["id"].split(",")
        return httpx.Response(200, json={"items": [
            {"id": i, "snippet": {"title": f"List {i}"}} for i in ids if i in playlists_found]})

    real = httpx.AsyncClient
    monkeypatch.setattr(youtube_client.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.MockTransport(handler), timeout=kw.get("timeout")))
    monkeypatch.setattr(audit_channel, "sub_niche_playlists",
                        lambda slug: {"depression_psychology": "PLdep", "work_failure_psychology": "PLwork"})
    return requests


def _channel(**over):
    base = dict(id=uuid.uuid4(), slug="mind_patterns", name="Mind Patterns", niche="x", status="paused",
                youtube_client_id=SECRETS[0], youtube_client_secret=SECRETS[1], youtube_refresh_token=SECRETS[2],
                youtube_daily_quota_units=10000, youtube_playlist_id_all_episodes="PLall")
    base.update(over)
    return Channel(**base)


async def test_the_checklist_from_two_read_calls(monkeypatch):
    requests = _wire(monkeypatch, playlists_found={"PLall", "PLdep"})
    channel = _channel()
    redis = _FakeRedis()
    client = youtube_client.YouTubeClient(channel, redis=redis)
    titles = ["Why You Procrastinate — Present Bias", "t" * 61, "a <b> title"]

    lines = await audit_channel.audit(channel, client, titles)
    by_item = {item: (status, detail) for status, item, detail in lines}

    api = [r for r in requests if r.url.host == "www.googleapis.com"]
    assert [r.url.path.rsplit("/", 1)[-1] for r in api] == ["channels", "playlists"]
    assert all(r.method == "GET" for r in requests if r.url.host == "www.googleapis.com")  # no write
    assert dict(api[0].url.params)["part"] == "snippet,brandingSettings,status"
    assert api[1].url.params["id"] == "PLall,PLdep,PLwork"
    used = sum(int(v) for k, v in redis.data.items() if k.startswith("yt_quota:"))
    assert used == 2 <= 10

    assert by_item["title"] == ("ok", "Mind Patterns")
    assert by_item["handle"] == ("ok", "@mindpatternspsych")
    assert by_item["default language"][0] == "ok"
    assert by_item["made for kids"][0] == "ok"
    assert by_item["banner"] == ("ok", "set")
    assert by_item["all-episodes playlist"] == ("ok", "'List PLall'")
    assert by_item["playlist depression_psychology"][0] == "ok"
    assert by_item["playlist work_failure_psychology"] == ("attention", "PLwork not found on YouTube")
    assert by_item["published titles: YouTube limits"][0] == "attention"
    assert by_item["published titles: YouTube limits"][1].startswith("1 of 3 break them")
    assert by_item["published titles: <= 60 characters"][1].startswith("1 of 3 longer")


async def test_an_unconfigured_all_episodes_playlist_needs_attention(monkeypatch):
    _wire(monkeypatch, playlists_found=set())
    channel = _channel(youtube_playlist_id_all_episodes=None)
    lines = await audit_channel.audit(channel, youtube_client.YouTubeClient(channel, redis=_FakeRedis()), [])
    by_item = {item: (status, detail) for status, item, detail in lines}
    assert by_item["all-episodes playlist"][0] == "attention"
    assert by_item["published titles"] == ("attention", "none imported (run setup with --import-published)")


async def test_a_channel_without_access_is_reported_not_called():
    channel = SimpleNamespace(slug="delta_ledger", youtube_refresh_token=None, youtube_client_id=None)

    class NoCalls:
        async def _get(self, *a, **k):
            raise AssertionError("no call without access")

    assert await audit_channel.audit(channel, NoCalls(), []) == [("attention", "access", "no access yet - nothing to audit")]


async def test_the_command_prints_no_credential(monkeypatch, capsys):
    _wire(monkeypatch, playlists_found={"PLall"})
    channel = _channel()

    class Session:
        def __init__(self):
            self.n = 0

        async def execute(self, query):
            self.n += 1
            rows = [channel] if self.n == 1 else ["A title"]
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: rows))

    @contextlib.asynccontextmanager
    async def session_factory():
        yield Session()

    rc = await audit_channel.run([], session_factory=session_factory,
                                 client_factory=lambda ch: youtube_client.YouTubeClient(ch, redis=_FakeRedis()))
    out = capsys.readouterr().out
    assert rc == 0
    assert "== mind_patterns (paused)" in out and "item(s) need attention" in out
    for secret in SECRETS:
        assert secret not in out


async def test_a_failed_audit_prints_only_the_kind(monkeypatch, capsys):
    channel = _channel()

    class Failing:
        async def _get(self, *a, **k):
            raise httpx.HTTPStatusError("body with rt-FAKE-3", request=httpx.Request("GET", "https://x"),
                                        response=httpx.Response(403, text="rt-FAKE-3"))

    class Session:
        def __init__(self):
            self.n = 0

        async def execute(self, query):
            self.n += 1
            rows = [channel] if self.n == 1 else []
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: rows))

    @contextlib.asynccontextmanager
    async def session_factory():
        yield Session()

    await audit_channel.run([], session_factory=session_factory, client_factory=lambda ch: Failing())
    out = capsys.readouterr().out
    assert "audit: failed (HTTPStatusError)" in out and "rt-FAKE-3" not in out
