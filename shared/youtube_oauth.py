"""Renewing a channel's YouTube refresh token from the dashboard (spec 0026).

The channels' OAuth clients are "Desktop app" clients: Google sends the browser back only to a
`localhost` address. So the owner opens the consent link, lands on a "cannot connect" page at
`http://localhost:8765/?code=...`, and pastes that address into the dashboard, which finishes the
exchange here. This module is the only place renewal talks to Google (FD-3).

Safety rules, each from the spec:
- a pasted address is accepted only for a renewal this dashboard started for that channel within
  RENEWAL_TTL seconds, and only for the newest one of that channel (R-5); that value is also what
  keeps a forged cross-site submission out (R-9);
- the new token is matched to the channel with its OWN access token - never through the redis
  access-token cache, which holds the old token's access (plan 0026, risk 3) - and refused for any
  other YouTube channel (R-4);
- no refresh token, client secret or code ever reaches a message or a log line (R-6): failures
  are told by kind and status code only.
"""

import base64
import hashlib
import json
import logging
import re
import secrets
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from shared.quota import QuotaExceeded, YouTubeQuotaTracker

logger = logging.getLogger(__name__)

# Exactly the scopes config/get_youtube_token.py asks for (spec 0026, R-2).
SCOPES = [
    "https://www.googleapis.com/auth/youtube",
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]
REDIRECT_URI = "http://localhost:8765/"
AUTH_URL = "https://accounts.google.com/o/oauth2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
CHANNELS_URL = "https://www.googleapis.com/youtube/v3/channels"
RENEWAL_TTL = 600  # seconds - "within the last 10 minutes"
COST_CHANNELS_LIST = 1
# What a request can raise: the network, or an unusable proxy address (httpx raises plain
# ValueError / ImportError for those).
REQUEST_ERRORS = (httpx.HTTPError, httpx.InvalidURL, ValueError, ImportError)

# Tests swap in an httpx.MockTransport; production leaves it None (a real connection).
HTTP_TRANSPORT: httpx.AsyncBaseTransport | None = None


def _state_key(state: str) -> str:
    return f"yt_renewal:{state}"


def _latest_key(channel_id) -> str:
    return f"yt_renewal_latest:{channel_id}"


def _used_key(state: str) -> str:
    return f"yt_renewal_used:{state}"


def access_token_key(channel_id) -> str:
    """The redis key YouTubeClient caches a channel's access token under."""
    return f"yt_access_token:{channel_id}"


def _client(proxy: str | None = None, timeout: float = 15) -> httpx.AsyncClient:
    if HTTP_TRANSPORT is not None:
        return httpx.AsyncClient(timeout=timeout, transport=HTTP_TRANSPORT)
    return httpx.AsyncClient(timeout=timeout, proxy=proxy or None)


def _json_object(response: httpx.Response) -> dict | None:
    try:
        data = response.json()
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _google_error(response: httpx.Response) -> str:
    """Google's own error words (e.g. "Token has been expired or revoked.") - never a value."""
    data = _json_object(response) or {}
    words = data.get("error_description") or data.get("error") or f"Google answered {response.status_code}"
    return str(words)[:200]


@dataclass
class ConnectionState:
    kind: str  # "working" | "dead" | "unknown"
    reason: str = ""


@dataclass
class Outcome:
    ok: bool
    message: str
    channel_title: str = ""
    refresh_token: str | None = field(default=None, repr=False)


async def connection_state(channel) -> ConnectionState:
    """One refresh-token exchange (no YouTube quota) - the only answer that cannot be stale."""
    if not (channel.youtube_client_id and channel.youtube_client_secret):
        return ConnectionState("dead", "no OAuth client stored")
    if not channel.youtube_refresh_token:
        return ConnectionState("dead", "no refresh token stored")
    try:
        async with _client(channel.youtube_proxy_url, timeout=10) as client:
            response = await client.post(TOKEN_URL, data={
                "client_id": channel.youtube_client_id,
                "client_secret": channel.youtube_client_secret,
                "refresh_token": channel.youtube_refresh_token,
                "grant_type": "refresh_token",
            })
    except REQUEST_ERRORS as exc:
        return ConnectionState("unknown", f"Google could not be reached ({type(exc).__name__})")
    if response.status_code == 200:
        return ConnectionState("working")
    # 408 and 429 say "ask again", not "this token is dead".
    if 400 <= response.status_code < 500 and response.status_code not in (408, 429):
        return ConnectionState("dead", _google_error(response))
    return ConnectionState("unknown", f"Google answered {response.status_code}")


async def start_renewal(channel, redis) -> str:
    """The consent link for this channel's own OAuth client; supersedes any earlier renewal."""
    if not channel.youtube_client_id:
        raise ValueError("no OAuth client stored for this channel")
    state = secrets.token_urlsafe(24)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    await redis.set(_state_key(state), json.dumps({"channel_id": str(channel.id), "verifier": verifier}),
                    ex=RENEWAL_TTL)
    await redis.set(_latest_key(channel.id), state, ex=RENEWAL_TTL)
    return AUTH_URL + "?" + urlencode({
        "response_type": "code",
        "client_id": channel.youtube_client_id,
        "redirect_uri": REDIRECT_URI,
        "scope": " ".join(SCOPES),
        "state": state,
        "access_type": "offline",
        "prompt": "consent",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    })


def parse_pasted(text: str) -> dict[str, str]:
    """{code, state, error} found in a pasted address (or bare query string); missing ones absent."""
    text = (text or "").strip()
    try:
        query = urlsplit(text).query if "?" in text else text
    except ValueError:  # not an address at all, e.g. "http://[x/?code=1"
        return {}
    found = parse_qs(query)
    return {key: found[key][0].strip() for key in ("code", "state", "error") if found.get(key) and found[key][0].strip()}


def _decode(value) -> str | None:
    if value is None:
        return None
    return value.decode() if isinstance(value, bytes) else str(value)


ALREADY_USED = ("this address was already used - reload this page in a few seconds; if the channel is still "
                "disconnected, start a new renewal")


def _refuse(channel, message: str) -> Outcome:
    logger.warning("youtube renewal: %s refused - %s", channel.slug, message)
    return Outcome(False, message)


async def complete_renewal(channel, pasted: str, redis) -> Outcome:
    """Every check of R-4/R-5; never changes the stored token - the caller stores an ok outcome's
    token, then calls finish_renewal. Odd pasted text and odd Google answers are refusals; only a
    redis failure raises, and the route tells it."""
    if not (channel.youtube_client_id and channel.youtube_client_secret):
        return _refuse(channel, "this channel has no OAuth client stored - set it up with channel setup first")
    if not channel.youtube_channel_id:
        return _refuse(channel, "this channel's YouTube channel id is not recorded, so the new token cannot be "
                                "matched to it - run channel setup first")
    params = parse_pasted(pasted)
    if "error" in params:
        error = re.sub(r"[^a-z_]", "", params["error"].lower())[:40] or "error"
        return _refuse(channel, f"consent was not given (Google: {error}) - start a new renewal and allow access")
    if "code" not in params:
        return _refuse(channel, "the pasted text holds no code - copy the whole address from the browser bar "
                                "after allowing access")
    state = params.get("state", "")
    if state and await redis.get(_used_key(state)):
        return _refuse(channel, ALREADY_USED)
    record_raw = _decode(await redis.get(_state_key(state))) if state else None
    if not record_raw:
        return _refuse(channel, "this address does not belong to a renewal started here in the last 10 minutes "
                                "- start a new renewal")
    record = json.loads(record_raw)
    if record.get("channel_id") != str(channel.id):
        return _refuse(channel, "this address belongs to another channel's renewal - paste it in that channel's box")
    if _decode(await redis.get(_latest_key(channel.id))) != state:
        return _refuse(channel, "a newer renewal was started for this channel - use the address from the newest "
                                "consent link")

    # Before the code is spent: a code works once, so a full quota must not cost a valid consent.
    quota = YouTubeQuotaTracker(redis, channel_id=str(channel.id),
                                daily_quota_units=channel.youtube_daily_quota_units)
    try:
        await quota.consume(COST_CHANNELS_LIST)
    except QuotaExceeded:
        return _refuse(channel, "the channel could not be confirmed today: its YouTube quota is used up - start "
                                "a new renewal tomorrow")
    # Atomic: of two submits (a double tap) only one may send the code to Google.
    if not await redis.set(_used_key(state), "1", ex=RENEWAL_TTL, nx=True):
        return _refuse(channel, ALREADY_USED)
    try:
        async with _client(channel.youtube_proxy_url) as client:
            response = await client.post(TOKEN_URL, data={
                "code": params["code"],
                "client_id": channel.youtube_client_id,
                "client_secret": channel.youtube_client_secret,
                "redirect_uri": REDIRECT_URI,
                "grant_type": "authorization_code",
                "code_verifier": record.get("verifier", ""),
            })
    except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
        await redis.delete(_used_key(state))  # the code never left: the same address still works
        return _refuse(channel, f"Google could not be reached ({type(exc).__name__}) - paste the address again")
    except REQUEST_ERRORS as exc:
        return _refuse(channel, f"Google did not answer ({type(exc).__name__}) - start a new renewal")
    if response.status_code != 200:
        return _refuse(channel, f"Google rejected the code ({_google_error(response)}) - a code works once and "
                                "only for minutes; start a new renewal")
    tokens = _json_object(response)
    if tokens is None:
        return _refuse(channel, "Google's answer could not be read - start a new renewal")
    refresh_token, access_token = tokens.get("refresh_token"), tokens.get("access_token")
    if not refresh_token or not access_token:
        return _refuse(channel, "Google returned no refresh token - start a new renewal")
    # The consent screen lets single permissions be left out. No "scope" in the answer means
    # "as requested" (RFC 6749, 5.1).
    if tokens.get("scope"):
        granted = str(tokens["scope"]).split()
        missing = [scope.rsplit("/", 1)[-1] for scope in SCOPES if scope not in granted]
        if missing:
            return _refuse(channel, f"not every permission was allowed (missing: {', '.join(missing)}) - start a "
                                    "new renewal and tick every box")

    try:
        async with _client(channel.youtube_proxy_url) as client:
            answer = await client.get(CHANNELS_URL, params={"part": "snippet", "mine": "true"},
                                      headers={"Authorization": f"Bearer {access_token}"})
    except REQUEST_ERRORS as exc:
        return _refuse(channel, f"could not confirm the channel: YouTube could not be reached "
                                f"({type(exc).__name__}) - start a new renewal later")
    if answer.status_code != 200:
        return _refuse(channel, f"could not confirm the channel: YouTube answered {answer.status_code} - "
                                "start a new renewal later")
    found = _json_object(answer)
    if found is None:
        return _refuse(channel, "could not confirm the channel: YouTube's answer could not be read - start a new "
                                "renewal later")
    items = found.get("items") or []
    if not items:
        return _refuse(channel, "the new access reaches no YouTube channel - at consent pick the channel's own "
                                "brand account")
    reached_id = items[0].get("id")
    reached_title = (items[0].get("snippet") or {}).get("title") or reached_id
    if reached_id != channel.youtube_channel_id:
        return _refuse(channel, f"this consent was given for {reached_title} ({reached_id}), not {channel.name} - "
                                f"start again and pick {channel.name}'s account; nothing was changed")
    return Outcome(True, f"Renewed - connected as {reached_title}", reached_title, refresh_token)


async def finish_renewal(channel, redis) -> None:
    """After the new token is stored: the renewal is single use, and no service may keep using an
    access token minted from the old one."""
    state = _decode(await redis.get(_latest_key(channel.id)))
    keys = [_latest_key(channel.id), access_token_key(channel.id)]
    if state:
        keys.append(_state_key(state))
    await redis.delete(*keys)
    logger.info("youtube renewal: %s renewed", channel.slug)
