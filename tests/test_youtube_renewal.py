"""Spec 0026 - renew a channel's YouTube connection from the dashboard.

Hermetic: Google is an httpx.MockTransport, redis is an in-memory fake, the database is three
monkeypatched helpers; the page is rendered from the real template through the real app (operator
login included). Every secret below is a known fake value, searched for in everything produced.
"""
import asyncio
import base64
import hashlib
import json
import logging
import uuid
from html import unescape
from urllib.parse import parse_qs, unquote, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

import dashboard.app.main as main
import scheduler.main as scheduler
from shared import youtube_oauth
from shared.config import settings
from shared.models import Channel

USER = "operator"
PASSWORD = "s3cret-Passw0rd-for-tests-xyz"
OLD_TOKEN = "1//old-refresh-FAKE-aaaa"
NEW_TOKEN = "1//new-refresh-FAKE-bbbb"
NEW_ACCESS = "ya29.new-access-FAKE-cccc"
CODE = "4/0code-FAKE-dddd"
SECRETS = [OLD_TOKEN, NEW_TOKEN, NEW_ACCESS, CODE, "dl-secret-FAKE-5555", "mp-secret-FAKE-2222"]


class FakeRedis:
    def __init__(self):
        self.data: dict[str, bytes] = {}
        self.ttl: dict[str, int] = {}

    # Each call yields once, as a real connection does: without it two submits never interleave
    # and the claim's atomicity (SET NX) would go untested.
    async def get(self, key):
        await asyncio.sleep(0)
        return self.data.get(key)

    async def set(self, key, value, ex=None, nx=False):
        await asyncio.sleep(0)
        if nx and key in self.data:
            return None
        self.data[key] = value.encode() if isinstance(value, str) else value
        if ex is not None:
            self.ttl[key] = ex
        return True

    async def delete(self, *keys):
        for key in keys:
            self.data.pop(key, None)

    async def incrby(self, key, units):
        await asyncio.sleep(0)
        value = int(self.data.get(key, b"0")) + units
        self.data[key] = str(value).encode()
        return value

    async def expire(self, key, seconds):
        self.ttl[key] = seconds

    async def aclose(self):
        return None


def _channel(slug, name, yt_id, secret, client_id=None):
    return Channel(id=uuid.uuid4(), slug=slug, name=name, niche="n", status="active",
                   youtube_channel_id=yt_id, youtube_handle=f"@{slug}",
                   youtube_client_id=client_id or f"{slug}-client-id", youtube_client_secret=secret,
                   youtube_refresh_token=OLD_TOKEN, youtube_daily_quota_units=10000)


class Google:
    """What Google answers; each test sets the parts it needs."""

    def __init__(self):
        self.refresh = {}          # refresh_token -> ("ok" | ("error", status, description) | "unreachable")
        self.code_answer = {"refresh_token": NEW_TOKEN, "access_token": NEW_ACCESS}
        self.code_status = 200
        self.code_raises = None    # an httpx exception class
        self.code_body = None      # raw text instead of code_answer
        self.channels_body = None
        self.reached = {"id": "UC-delta", "snippet": {"title": "Delta Ledger"}}
        self.channels_status = 200
        self.channels_unreachable = False
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path == "/token":
            form = parse_qs(request.content.decode())
            if form["grant_type"] == ["refresh_token"]:
                answer = self.refresh.get(form["refresh_token"][0], "ok")
                if answer == "unreachable":
                    raise httpx.ConnectError("down", request=request)
                if answer == "ok":
                    return httpx.Response(200, json={"access_token": "x", "expires_in": 3600})
                _, status, description = answer
                return httpx.Response(status, json={"error": "invalid_grant", "error_description": description})
            if self.code_raises:
                raise self.code_raises("down", request=request)
            if self.code_body is not None:
                return httpx.Response(200, text=self.code_body)
            return httpx.Response(self.code_status, json=self.code_answer if self.code_status == 200
                                  else {"error": "invalid_grant", "error_description": "Bad Request"})
        if request.url.path == "/youtube/v3/channels":
            if self.channels_unreachable:
                raise httpx.ConnectError("down", request=request)
            assert request.headers["Authorization"] == f"Bearer {NEW_ACCESS}"  # the NEW token's own access
            if self.channels_body is not None:
                return httpx.Response(200, text=self.channels_body)
            items = [self.reached] if self.reached else []
            return httpx.Response(self.channels_status, json={"items": items})
        raise AssertionError(f"unexpected call {request.url}")


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setattr(settings, "dashboard_username", USER)
    monkeypatch.setattr(settings, "dashboard_password", PASSWORD)
    google, redis = Google(), FakeRedis()
    monkeypatch.setattr(youtube_oauth, "HTTP_TRANSPORT", httpx.MockTransport(google.handler))
    dl = _channel("delta_ledger", "Delta Ledger", "UC-delta", "dl-secret-FAKE-5555")
    mp = _channel("mind_patterns", "Mind Patterns", "UC-mind", "mp-secret-FAKE-2222")
    state = {"channels": [dl, mp], "stored": [], "google": google, "redis": redis, "dl": dl, "mp": mp,
             "store_fails": False}

    async def channels():
        return [c for c in state["channels"] if c.youtube_client_id]

    async def by_slug(slug):
        return next((c for c in state["channels"] if c.slug == slug), None)

    async def store(channel_id, token):
        if state["store_fails"]:
            raise RuntimeError(f"INSERT failed, parameters: {token}")
        state["stored"].append((channel_id, token))
        next(c for c in state["channels"] if c.id == channel_id).youtube_refresh_token = token

    monkeypatch.setattr(main, "_connection_channels", channels)
    monkeypatch.setattr(main, "_channel_by_slug", by_slug)
    monkeypatch.setattr(main, "_store_refresh_token", store)
    monkeypatch.setattr(main, "_renewal_redis", lambda: redis)
    state["client"] = TestClient(main.app, raise_server_exceptions=False)
    return state


def _start(env, slug="delta_ledger") -> tuple[str, dict]:
    response = env["client"].post(f"/youtube-connections/{slug}/start", auth=(USER, PASSWORD))
    assert response.status_code == 200
    href = unescape(response.text.split('class="consent" href="', 1)[1].split('"', 1)[0])
    return href, {k: v[0] for k, v in parse_qs(urlsplit(href).query).items()}


def _complete(env, pasted, slug="delta_ledger") -> tuple[str | None, str | None, httpx.Response]:
    response = env["client"].post(f"/youtube-connections/{slug}/complete", data={"pasted": pasted},
                                  auth=(USER, PASSWORD), follow_redirects=False)
    assert response.status_code == 303
    query = parse_qs(urlsplit(response.headers["location"]).query)
    return query.get("msg", [None])[0], query.get("error", [None])[0], response


def _returned(state, code=CODE):
    return f"http://localhost:8765/?state={state}&code={code}&scope=https://www.googleapis.com/auth/youtube"


# --- AC-1 -----------------------------------------------------------------------------------------

def test_page_shows_live_state_per_channel(env):
    extra = _channel("third", "Third", "UC-3", "third-secret")
    extra.youtube_refresh_token = "1//third-FAKE"
    env["channels"].append(extra)
    env["dl"].youtube_refresh_token = "1//dead-FAKE"
    env["google"].refresh = {"1//dead-FAKE": ("error", 400, "Token has been expired or revoked."),
                             "1//third-FAKE": "unreachable"}

    html = env["client"].get("/youtube-connections", auth=(USER, PASSWORD)).text

    assert "Connected as @mind_patterns" in html
    assert "Disconnected: Token has been expired or revoked." in html
    assert "Could not check: Google could not be reached (ConnectError)" in html
    for slug in ("delta_ledger", "mind_patterns", "third"):  # every channel can be renewed
        assert html.count(f'action="/youtube-connections/{slug}/start"') == 1
    assert "No channel has YouTube keys yet" not in html


@pytest.mark.parametrize("status, kind", [(400, "dead"), (401, "dead"), (408, "unknown"), (429, "unknown"),
                                          (500, "unknown")])
async def test_a_busy_google_is_not_a_dead_token(env, status, kind):
    env["google"].refresh = {OLD_TOKEN: ("error", status, "words")}
    assert (await youtube_oauth.connection_state(env["dl"])).kind == kind


async def test_the_live_check_goes_through_the_channels_proxy(env, monkeypatch):
    seen, real = [], youtube_oauth._client
    monkeypatch.setattr(youtube_oauth, "_client",
                        lambda proxy=None, timeout=15: seen.append(proxy) or real(proxy, timeout))
    env["dl"].youtube_proxy_url = "http://proxy.example:3128"
    assert (await youtube_oauth.connection_state(env["dl"])).kind == "working"
    assert seen == ["http://proxy.example:3128"]


async def test_an_unusable_proxy_reads_as_could_not_check(env, monkeypatch):
    monkeypatch.setattr(youtube_oauth, "HTTP_TRANSPORT", None)
    env["dl"].youtube_proxy_url = "nonsense://proxy.example"
    assert (await youtube_oauth.connection_state(env["dl"])).kind == "unknown"


def test_page_empty_state(env):
    env["channels"].clear()
    html = env["client"].get("/youtube-connections", auth=(USER, PASSWORD)).text
    assert "No channel has YouTube keys yet." in html


def test_channel_without_client_is_not_listed(env):
    env["mp"].youtube_client_id = None
    html = env["client"].get("/youtube-connections", auth=(USER, PASSWORD)).text
    assert "Mind Patterns" not in html and "Delta Ledger" in html


# --- AC-2 -----------------------------------------------------------------------------------------

def test_consent_link_uses_channel_client_and_scopes(env):
    href, params = _start(env)

    assert href.startswith("https://accounts.google.com/o/oauth2/auth?")
    assert params["client_id"] == "delta_ledger-client-id"
    assert params["redirect_uri"] == "http://localhost:8765/"
    assert params["scope"].split() == [
        "https://www.googleapis.com/auth/youtube",
        "https://www.googleapis.com/auth/youtube.upload",
        "https://www.googleapis.com/auth/youtube.force-ssl",
        "https://www.googleapis.com/auth/yt-analytics.readonly",
    ]
    assert (params["access_type"], params["prompt"], params["code_challenge_method"]) == ("offline", "consent", "S256")
    assert params["response_type"] == "code"
    assert env["redis"].ttl[f"yt_renewal:{params['state']}"] == 600  # within the last 10 minutes


def test_each_renewal_gets_its_own_state(env):
    _, first = _start(env)
    _, second = _start(env)
    assert first["state"] != second["state"]
    assert first["code_challenge"] != second["code_challenge"]


def test_scopes_match_the_manual_script():
    source = open("config/get_youtube_token.py", encoding="utf-8").read()
    for scope in youtube_oauth.SCOPES:
        assert f'"{scope}"' in source


# --- AC-3 -----------------------------------------------------------------------------------------

def test_same_channel_token_is_stored_and_cache_dropped(env):
    dl, redis = env["dl"], env["redis"]
    redis.data[youtube_oauth.access_token_key(dl.id)] = b"ya29.old-access"
    _, params = _start(env)

    msg, error, _ = _complete(env, _returned(params["state"]))

    assert error is None
    assert msg == "Delta Ledger: Renewed - connected as Delta Ledger"
    assert env["stored"] == [(dl.id, NEW_TOKEN)]
    assert youtube_oauth.access_token_key(dl.id) not in redis.data
    assert not any(k.startswith(("yt_renewal:", "yt_renewal_latest:")) for k in redis.data)  # single use
    exchange = next(r for r in env["google"].requests if b"authorization_code" in r.content)
    form = parse_qs(exchange.content.decode())
    verifier = form["code_verifier"][0]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    assert challenge == params["code_challenge"]  # PKCE ties the code to this renewal
    assert form["redirect_uri"] == ["http://localhost:8765/"]
    tracker = youtube_oauth.YouTubeQuotaTracker(redis, channel_id=str(dl.id), daily_quota_units=10000)
    assert redis.data[tracker._today_key()] == b"1"  # one channels.list, through the quota tracker


def _exchanges(env) -> int:
    return sum(b"authorization_code" in r.content for r in env["google"].requests)


async def test_a_double_submit_sends_the_code_once(env):
    _, params = _start(env)
    pasted = _returned(params["state"])

    outcomes = await asyncio.gather(*(youtube_oauth.complete_renewal(env["dl"], pasted, env["redis"])
                                      for _ in range(2)))

    assert _exchanges(env) == 1
    assert sorted(o.ok for o in outcomes) == [False, True]
    assert "already used" in next(o.message for o in outcomes if not o.ok)


def test_a_late_second_submit_says_already_used(env):
    _, params = _start(env)
    assert _complete(env, _returned(params["state"]))[1] is None
    _, error, _ = _complete(env, _returned(params["state"]))
    assert "this address was already used" in error
    assert _exchanges(env) == 1 and len(env["stored"]) == 1


def test_the_same_address_works_after_google_was_unreachable(env):
    env["google"].code_raises = httpx.ConnectError
    _, params = _start(env)
    _, error, _ = _complete(env, _returned(params["state"]))
    assert "paste the address again" in error
    env["google"].code_raises = None
    assert _complete(env, _returned(params["state"]))[1] is None
    assert env["stored"] == [(env["dl"].id, NEW_TOKEN)]


def test_an_address_stays_used_after_a_timeout(env):
    pasted, _ = _case_code_exchange_times_out(env)  # Google may have taken the code
    _complete(env, pasted)
    env["google"].code_raises = None
    msg, error, _ = _complete(env, pasted)
    assert msg is None and "already used" in error and "reload this page in a few seconds" in error
    assert _exchanges(env) == 1 and env["stored"] == []


def test_full_permissions_are_accepted(env):
    env["google"].code_answer["scope"] = " ".join(reversed(youtube_oauth.SCOPES))
    _, params = _start(env)
    assert _complete(env, _returned(params["state"]))[1] is None and env["stored"]


def test_a_full_quota_does_not_spend_the_code(env):
    pasted, _ = _case_quota_used_up(env)
    _complete(env, pasted)
    assert _exchanges(env) == 0


def test_a_failed_cache_clear_still_reports_the_renewal(env, monkeypatch):
    _, params = _start(env)

    async def down(*_keys):
        raise ConnectionError("redis down")

    monkeypatch.setattr(env["redis"], "delete", down)
    msg, error, _ = _complete(env, _returned(params["state"]))
    assert error is None and env["stored"] == [(env["dl"].id, NEW_TOKEN)]
    assert "Renewed" in msg and "uploads may fail for up to an hour" in msg


def test_redis_down_is_told_and_changes_nothing(env, monkeypatch):
    _, params = _start(env)

    async def down(*_args, **_kwargs):
        raise ConnectionError("redis down")

    monkeypatch.setattr(env["redis"], "get", down)
    monkeypatch.setattr(env["redis"], "set", down)
    msg, error, _ = _complete(env, _returned(params["state"]))
    assert msg is None and "could not be finished (ConnectionError)" in error
    response = env["client"].post("/youtube-connections/delta_ledger/start", auth=(USER, PASSWORD),
                                  follow_redirects=False)
    assert "could not be started" in unquote(response.headers["location"])
    assert env["stored"] == [] and env["dl"].youtube_refresh_token == OLD_TOKEN


class _DbSession:
    """A get_session() stand-in: hands out one channel, keeps the queries and what commit saw."""

    def __init__(self, channel):
        self.channel, self.queries, self.committed = channel, [], None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, model, key):
        assert model is Channel and key == self.channel.id
        return self.channel

    async def execute(self, query):
        self.queries.append(str(query.compile(compile_kwargs={"literal_binds": True})))
        return _Result([self.channel])

    async def commit(self):
        self.committed = _columns(self.channel)


def _columns(channel) -> dict:
    return {c.key: getattr(channel, c.key) for c in Channel.__table__.columns}


async def test_storing_writes_only_the_refresh_token_and_commits(monkeypatch):
    channel = _channel("delta_ledger", "Delta Ledger", "UC-delta", "dl-secret-FAKE-5555")
    session, before = _DbSession(channel), _columns(channel)
    monkeypatch.setattr(main, "get_session", lambda: session)

    await main._store_refresh_token(channel.id, NEW_TOKEN)

    assert session.committed == {**before, "youtube_refresh_token": NEW_TOKEN}


async def test_the_page_lists_only_channels_with_a_client(monkeypatch):
    channel = _channel("delta_ledger", "Delta Ledger", "UC-delta", "dl-secret-FAKE-5555")
    session = _DbSession(channel)
    monkeypatch.setattr(main, "get_session", lambda: session)

    assert await main._connection_channels() == [channel]

    where = session.queries[0].split("WHERE", 1)[1]
    assert "channels.youtube_client_id IS NOT NULL" in where and "ORDER BY channels.slug" in where


def test_access_token_key_is_the_clients_key(env):
    from shared.youtube_client import YouTubeClient

    assert YouTubeClient(env["dl"], redis=FakeRedis())._token_key == youtube_oauth.access_token_key(env["dl"].id)


def test_a_bare_query_string_is_accepted(env):
    _, params = _start(env)
    msg, error, _ = _complete(env, f"state={params['state']}&code={CODE}")
    assert error is None and env["stored"]


# --- AC-4 -----------------------------------------------------------------------------------------

def test_other_channel_token_is_refused_and_store_untouched(env):
    env["google"].reached = {"id": "UC-mind", "snippet": {"title": "Mind Patterns"}}
    env["redis"].data[youtube_oauth.access_token_key(env["dl"].id)] = b"ya29.old-access"
    _, params = _start(env)

    msg, error, _ = _complete(env, _returned(params["state"]))

    assert msg is None
    assert "this consent was given for Mind Patterns (UC-mind), not Delta Ledger" in error
    assert env["stored"] == [] and env["dl"].youtube_refresh_token == OLD_TOKEN
    assert youtube_oauth.access_token_key(env["dl"].id) in env["redis"].data


# --- AC-5 -----------------------------------------------------------------------------------------

def _case_no_code(env):
    _start(env)
    return "just some text", "the pasted text holds no code"


def _case_unknown(env):
    _start(env)
    return _returned("not-a-renewal"), "does not belong to a renewal started here in the last 10 minutes"


def _case_expired(env):
    _, params = _start(env)
    env["redis"].data.pop(f"yt_renewal:{params['state']}")  # what redis does after the 600 s TTL
    return _returned(params["state"]), "does not belong to a renewal started here in the last 10 minutes"


def _case_other_channels_renewal(env):
    _, params = _start(env, "mind_patterns")
    return _returned(params["state"]), "belongs to another channel's renewal"


def _case_superseded(env):
    _, first = _start(env)
    _start(env)
    return _returned(first["state"]), "a newer renewal was started for this channel"


def _case_denied(env):
    _, params = _start(env)
    return f"http://localhost:8765/?error=access_denied&state={params['state']}", \
        "consent was not given (Google: access_denied)"


def _case_code_rejected(env):
    env["google"].code_status = 400
    _, params = _start(env)
    return _returned(params["state"]), "Google rejected the code (Bad Request)"


def _case_no_refresh_token(env):
    env["google"].code_answer = {"access_token": NEW_ACCESS}
    _, params = _start(env)
    return _returned(params["state"]), "Google returned no refresh token"


def _case_no_client(env):
    _, params = _start(env)
    env["dl"].youtube_client_secret = None
    return _returned(params["state"]), "has no OAuth client stored"


def _case_no_channel_id(env):
    _, params = _start(env)
    env["dl"].youtube_channel_id = None
    return _returned(params["state"]), "YouTube channel id is not recorded"


def _case_quota_used_up(env):
    _, params = _start(env)
    tracker = youtube_oauth.YouTubeQuotaTracker(env["redis"], channel_id=str(env["dl"].id), daily_quota_units=10000)
    env["redis"].data[tracker._today_key()] = b"10000"
    return _returned(params["state"]), "its YouTube quota is used up"


def _case_youtube_refuses(env):
    env["google"].channels_status = 403
    _, params = _start(env)
    return _returned(params["state"]), "could not confirm the channel: YouTube answered 403"


def _case_youtube_unreachable(env):
    env["google"].channels_unreachable = True
    _, params = _start(env)
    return _returned(params["state"]), "could not confirm the channel: YouTube could not be reached (ConnectError)"


def _case_reaches_no_channel(env):
    env["google"].reached = None
    _, params = _start(env)
    return _returned(params["state"]), "the new access reaches no YouTube channel"


def _case_store_fails(env):
    env["store_fails"] = True
    _, params = _start(env)
    return _returned(params["state"]), "the new token could not be saved (RuntimeError)"


def _case_permission_left_out(env):
    env["google"].code_answer["scope"] = " ".join(s for s in youtube_oauth.SCOPES if "analytics" not in s)
    _, params = _start(env)
    return _returned(params["state"]), "not every permission was allowed (missing: yt-analytics.readonly)"


def _case_not_an_address(env):
    _start(env)
    return f"http://[x/?code={CODE}", "the pasted text holds no code"


def _case_code_answer_is_html(env):
    env["google"].code_body = "<html>hello</html>"
    _, params = _start(env)
    return _returned(params["state"]), "Google's answer could not be read"


def _case_code_answer_is_a_list(env):
    env["google"].code_body = "[]"
    _, params = _start(env)
    return _returned(params["state"]), "Google's answer could not be read"


def _case_channel_answer_is_html(env):
    env["google"].channels_body = "<html>hello</html>"
    _, params = _start(env)
    return _returned(params["state"]), "YouTube's answer could not be read"


def _case_code_exchange_times_out(env):
    env["google"].code_raises = httpx.ReadTimeout
    _, params = _start(env)
    return _returned(params["state"]), "Google did not answer (ReadTimeout) - start a new renewal"


CASES = [_case_no_code, _case_unknown, _case_expired, _case_other_channels_renewal, _case_superseded,
         _case_denied, _case_code_rejected, _case_no_refresh_token, _case_no_client, _case_no_channel_id,
         _case_quota_used_up, _case_youtube_refuses, _case_youtube_unreachable, _case_reaches_no_channel,
         _case_store_fails, _case_permission_left_out, _case_not_an_address, _case_code_answer_is_html,
         _case_code_answer_is_a_list, _case_channel_answer_is_html, _case_code_exchange_times_out]


@pytest.mark.parametrize("case", CASES, ids=[c.__name__[6:] for c in CASES])
def test_refusals_leave_token_unchanged(env, case):
    pasted, says = case(env)

    msg, error, _ = _complete(env, pasted)

    assert msg is None
    assert error.startswith("Delta Ledger: ") and says in error
    assert env["stored"] == [] and env["dl"].youtube_refresh_token == OLD_TOKEN


def test_unknown_channel_is_404(env):
    response = env["client"].post("/youtube-connections/nope/start", auth=(USER, PASSWORD))
    assert response.status_code == 404
    response = env["client"].post("/youtube-connections/nope/complete", data={"pasted": "x"},
                                  auth=(USER, PASSWORD))
    assert response.status_code == 404


def test_start_without_client_is_refused(env):
    env["dl"].youtube_client_id = None
    response = env["client"].post("/youtube-connections/delta_ledger/start", auth=(USER, PASSWORD),
                                  follow_redirects=False)
    assert response.status_code == 303
    assert "has no OAuth client stored" in parse_qs(urlsplit(response.headers["location"]).query)["error"][0]


# --- AC-6 -----------------------------------------------------------------------------------------

def test_no_secret_in_pages_or_logs(env, caplog):
    caplog.set_level(logging.DEBUG)
    seen = []
    env["dl"].youtube_refresh_token = OLD_TOKEN
    env["google"].refresh = {OLD_TOKEN: ("error", 400, "Token has been expired or revoked.")}
    seen.append(env["client"].get("/youtube-connections", auth=(USER, PASSWORD)).text)
    for case in CASES:
        env["google"].__init__()
        env["store_fails"] = False
        env["dl"].youtube_client_secret, env["dl"].youtube_channel_id = "dl-secret-FAKE-5555", "UC-delta"
        pasted, _ = case(env)
        _, _, response = _complete(env, pasted)
        seen.append(unquote(response.headers["location"]))
        env["redis"].data.clear()
    env["google"].__init__()
    env["store_fails"] = False
    href, params = _start(env)
    verifier = json.loads(env["redis"].data[f"yt_renewal:{params['state']}"])["verifier"]
    seen.append(href)
    _, _, response = _complete(env, _returned(params["state"]))
    seen.append(unquote(response.headers["location"]))
    seen.append(env["client"].get("/youtube-connections", auth=(USER, PASSWORD)).text)

    everything = "\n".join(seen) + caplog.text
    assert "Renewed - connected as Delta Ledger" in everything  # the success path really ran
    for value in SECRETS:
        assert value not in everything, value
    assert verifier not in everything and params["code_challenge"] not in caplog.text


def test_outcome_repr_hides_the_token():
    outcome = youtube_oauth.Outcome(True, "ok", "Delta Ledger", NEW_TOKEN)
    assert NEW_TOKEN not in repr(outcome)


# --- AC-7 -----------------------------------------------------------------------------------------

def test_renewal_routes_need_login(env):
    client = env["client"]
    assert client.get("/youtube-connections").status_code == 401
    assert client.post("/youtube-connections/delta_ledger/start").status_code == 401
    assert client.post("/youtube-connections/delta_ledger/complete", data={"pasted": "x"}).status_code == 401
    assert client.get("/youtube-connections", auth=(USER, "wrong")).status_code == 401
    assert env["redis"].data == {} and env["stored"] == []


# --- AC-9 -----------------------------------------------------------------------------------------

class _Result:
    def __init__(self, rows):
        self.rows = rows

    def scalars(self):
        return self

    def all(self):
        return self.rows


class _Session:
    def __init__(self, rows):
        self.rows = rows

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, _query):
        return _Result(self.rows)


@pytest.mark.parametrize("configured, expected", [
    ("http://dash.example:8081/", "http://dash.example:8081/youtube-connections"),
    ("", "the dashboard's YouTube connections page (/youtube-connections)"),
])
async def test_alert_links_renewal_page_when_configured(monkeypatch, configured, expected):
    dead = _channel("delta_ledger", "Delta Ledger", "UC-delta", "dl-secret-FAKE-5555")
    sent = []
    monkeypatch.setattr(settings, "dashboard_public_url", configured)
    monkeypatch.setattr(scheduler, "get_session", lambda: _Session([dead]))

    async def notify(text):
        sent.append(text)
        return True

    monkeypatch.setattr(scheduler, "notify_telegram", notify)
    real_client = httpx.AsyncClient
    transport = httpx.MockTransport(lambda r: httpx.Response(400, json={"error": "invalid_grant"}))
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real_client(transport=transport, timeout=kw.get("timeout")))

    await scheduler.check_youtube_tokens({})

    assert len(sent) == 1
    assert "delta_ledger" in sent[0] and expected in sent[0]
    assert "get_youtube_token.py" not in sent[0]
    assert OLD_TOKEN not in sent[0] and "dl-secret-FAKE-5555" not in sent[0]
