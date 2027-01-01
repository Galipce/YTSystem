"""Spec 0031 - a second subscription key takes over when Claude refuses the first.

The CLI is never started and no message leaves: starter, sender and clock are fakes.
"""

import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from services.claude_text import runner
from services.claude_text.main import create_app
from shared import llm_client as llm_module
from shared.config import settings
from shared.llm_allowance import Allowance
from shared.llm_client import ClaudeCodeRefused, LLMClient
from shared.models import LlmPause, LlmUsageDay

ONE = "sk-ant-oat01-first-key"
TWO = "sk-ant-oat01-second-key"
DISABLED = (
    "Your organization has disabled Claude subscription access for Claude Code · Use an Anthropic "
    "API key instead, or ask your admin to enable access"
)


def answer(result="hello", structured=None, is_error=False):
    payload = {"type": "result", "subtype": "success", "is_error": is_error, "result": result}
    if structured is not None:
        payload["structured_output"] = structured
    return runner.ProcessResult(1 if is_error else 0, json.dumps(payload), "")


def failure(text):
    return answer(result=text, is_error=True)


class Cli:
    """Answers by key: `says[key]` is an outcome, or a list used up one by one, then "hello"."""

    def __init__(self, **says):
        self.says = {ONE: says.get("one"), TWO: says.get("two")}
        self.envs: list[dict] = []

    @property
    def used(self) -> list[str]:
        return [env["CLAUDE_CODE_OAUTH_TOKEN"] for env in self.envs]

    async def __call__(self, argv, stdin, env, cwd, timeout):
        self.envs.append(env)
        outcome = self.says[env["CLAUDE_CODE_OAUTH_TOKEN"]]
        if isinstance(outcome, list):
            outcome = outcome.pop(0) if outcome else None
        if isinstance(outcome, Exception):
            raise outcome
        return outcome or answer()


class Sender:
    def __init__(self, delivers=True, delay=0.0):
        self.delivers, self.delay = delivers, delay
        self.tried: list[str] = []

    async def __call__(self, text):
        self.tried.append(text)
        await asyncio.sleep(self.delay)
        return self.delivers


class Clock:
    def __init__(self):
        self.now = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.now


@pytest.fixture
async def allowance(tmp_path, monkeypatch):
    for name, value in (
        ("claude_daily_request_cap", 100), ("claude_code_oauth_token", ONE), ("claude_code_oauth_token_2", TWO),
        ("claude_max_concurrent", 1), ("claude_text_model", "claude-haiku-5-5"), ("text_provider", "claude_code"),
    ):
        monkeypatch.setattr(settings, name, value)
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'keys.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(LlmUsageDay.__table__.create)
        await conn.run_sync(LlmPause.__table__.create)
    yield Allowance(
        session_factory=async_sessionmaker(engine, expire_on_commit=False), notify=Sender(), now=Clock()
    )
    await engine.dispose()


def gateway(cli, allowance, sender=None):
    app = create_app(starter=cli, allowance=allowance, env={}, now=allowance._now, notify=sender or Sender())
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://claude_text")


async def ask(client, **body):
    return await client.post("/generate", json={"prompt": "write something", **body})


# CB-1


@pytest.mark.parametrize("refusal", [
    DISABLED, "OAuth token has expired · Please run /login", "Invalid bearer token",
    "Failed to authenticate: OAuth token revoked. Set CLAUDE_CODE_OAUTH_TOKEN to a new token",
])
async def test_a_refused_key_hands_the_request_to_the_other(allowance, refusal):
    cli = Cli(one=failure(refusal), two=[answer("text"), answer(structured={"title": "ok"})])
    async with gateway(cli, allowance) as client:
        reply = await ask(client)
        assert (reply.status_code, reply.json()) == (200, {"result": "text"})
        assert cli.used == [ONE, TWO]
        assert (await ask(client, schema={"type": "object"})).json() == {"result": {"title": "ok"}}


async def test_a_refused_web_search_is_tried_with_the_other_key(allowance):
    def search_run(url, result):
        events = [
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "s1", "name": "WebSearch"}]}},
            {"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "s1", "content": f'Links: [{{"title": "t", "url": "{url}"}}]'}]}},
            result,
        ]
        return "\n".join(json.dumps(e) for e in events)

    bad = search_run("https://refused.example", {"type": "result", "is_error": True, "result": DISABLED})
    good = search_run("https://good.example", {
        "type": "result", "subtype": "success", "is_error": False, "result": "", "structured_output": {"claims": []}})
    cli = Cli(one=runner.ProcessResult(1, bad, ""), two=runner.ProcessResult(0, good, ""))
    async with gateway(cli, allowance) as client:
        reply = await ask(client, schema={"type": "object"}, web_search=True)
    assert reply.json()["result"] == {"claims": []}
    # what the refused attempt had found is not this answer's source
    assert [s["url"] for s in reply.json()["searched"]] == ["https://good.example"]


# CB-2


async def test_the_working_key_stays_until_the_hour_is_over(allowance):
    cli = Cli(one=failure(DISABLED))
    async with gateway(cli, allowance) as client:
        await ask(client)
        allowance._now.now += timedelta(minutes=59)
        await ask(client)
        assert cli.used == [ONE, TWO, TWO]
        allowance._now.now += timedelta(minutes=2)
        await ask(client)
    assert cli.used == [ONE, TWO, TWO, ONE, TWO]


async def test_a_recovered_first_key_is_used_again(allowance):
    cli, sender = Cli(one=[failure(DISABLED)]), Sender()
    async with gateway(cli, allowance, sender) as client:
        await ask(client)
        allowance._now.now += timedelta(minutes=61)
        await ask(client)
        await ask(client)
        assert cli.used == [ONE, TWO, ONE, ONE]
        cli.says[ONE] = failure(DISABLED)
        await ask(client)
    assert len(sender.tried) == 2  # it had worked in between: a new refusal, a new message


async def test_refused_again_after_the_hour(allowance):
    cli, sender = Cli(one=failure(DISABLED)), Sender()
    async with gateway(cli, allowance, sender) as client:
        await ask(client)
        allowance._now.now += timedelta(minutes=61)
        assert (await ask(client)).status_code == 200
        allowance._now.now += timedelta(minutes=59)
        await ask(client)  # still inside the new hour
    assert cli.used == [ONE, TWO, ONE, TWO, TWO]
    assert len(sender.tried) == 1


async def test_a_restart_tries_the_first_key_again(allowance):
    cli = Cli(one=[failure(DISABLED)])
    async with gateway(cli, allowance) as client:
        await ask(client)
    async with gateway(cli, allowance) as client:
        await ask(client)
    assert cli.used == [ONE, TWO, ONE]


# CB-3


async def test_one_message_per_refusal(allowance):
    sender = Sender()
    async with gateway(Cli(one=failure(DISABLED)), allowance, sender) as client:
        for _ in range(3):
            await ask(client)
    assert len(sender.tried) == 1
    text = sender.tried[0]
    assert "the key in CLAUDE_CODE_OAUTH_TOKEN (" in text
    assert "disabled Claude subscription access" in text
    assert "CLAUDE_CODE_OAUTH_TOKEN_2 is used from now on" in text


async def test_an_undelivered_message_is_tried_again(allowance):
    sender = Sender(delivers=False)
    async with gateway(Cli(one=failure(DISABLED)), allowance, sender) as client:
        await ask(client)
        sender.delivers = True
        await ask(client)
        await ask(client)
    assert len(sender.tried) == 2


async def test_a_failing_sender_never_breaks_the_answer(allowance):
    async def broken(_text):
        raise RuntimeError("no network")

    async with gateway(Cli(one=failure(DISABLED)), allowance, broken) as client:
        assert (await ask(client)).status_code == 200


async def test_overlapping_requests_send_one_message(allowance):
    sender = Sender(delay=0.1)
    async with gateway(Cli(one=failure(DISABLED), two=failure(DISABLED)), allowance, sender) as client:
        await asyncio.gather(ask(client), ask(client), ask(client))
    assert len([t for t in sender.tried if "the key in CLAUDE_CODE_OAUTH_TOKEN (" in t]) == 1
    assert len([t for t in sender.tried if "the key in CLAUDE_CODE_OAUTH_TOKEN_2 (" in t]) == 1


@pytest.mark.parametrize("at_the_cut", [False, True])
@pytest.mark.parametrize("text", [DISABLED, "API Error: 529 overloaded", "You've hit your weekly limit", None])
async def test_the_key_is_never_shown(allowance, caplog, at_the_cut, text):
    caplog.set_level(logging.DEBUG)
    # An error text is cut at 300 characters, that of an invalid answer at 200: the key lies across the cut.
    prefix = "x" * ((300 if text else 200) - 11) + " " if at_the_cut else ""
    said = f"{prefix}{ONE} {text or 'no json'}"
    cli, sender = Cli(one=failure(said) if text else answer(said), two=failure(f"{TWO} {DISABLED}")), Sender()
    async with gateway(cli, allowance, sender) as client:
        first = await ask(client, schema={"type": "object"})
        second = await ask(client, schema={"type": "object"})
    seen = "\n".join([first.text, second.text, caplog.text, *sender.tried, *allowance._notify.tried])
    assert first.status_code != 200 and "[key" in seen
    assert "sk-ant" not in seen


# CB-4


async def test_both_refused_is_one_sign_in_failure(allowance, monkeypatch):
    async def no_sleep(_seconds):
        return None

    cli, sender = Cli(one=failure(DISABLED), two=failure("OAuth token has expired")), Sender()
    client = LLMClient()
    client._claude_code_transport = httpx.ASGITransport(
        app=create_app(starter=cli, allowance=allowance, env={}, now=allowance._now, notify=sender))
    requests, once = [], client._claude_code_once

    async def counted(*args, **kwargs):
        requests.append(args)
        return await once(*args, **kwargs)

    client._claude_code_once = counted
    with monkeypatch.context() as m:
        m.setattr(llm_module.asyncio, "sleep", no_sleep)
        with pytest.raises(ClaudeCodeRefused) as refused:
            await client.generate_json(prompt="x", schema={"type": "object", "required": ["title"]})
    assert refused.value.kind == "sign_in"
    message = str(refused.value)
    assert "CLAUDE_CODE_OAUTH_TOKEN: Your organization" in message
    assert "CLAUDE_CODE_OAUTH_TOKEN_2: OAuth token has expired" in message
    assert len(requests) == 1 and cli.used == [ONE, TWO]
    assert len(sender.tried) == 2 and all("stands still" in t for t in sender.tried)

    # both left out: the next request fails the same way and starts nothing
    with pytest.raises(ClaudeCodeRefused):
        await client.generate_json(prompt="x", schema={"type": "object"})
    assert len(cli.used) == 2 and await allowance.used() == 2


# PB-1


async def test_one_key_is_tried_on_every_request(allowance, monkeypatch):
    monkeypatch.setattr(settings, "claude_code_oauth_token_2", "")
    cli, sender = Cli(one=[failure(DISABLED), failure(DISABLED)]), Sender()
    async with gateway(cli, allowance, sender) as client:
        assert [(await ask(client)).status_code for _ in range(3)] == [401, 401, 200]
    assert cli.used == [ONE] * 3
    assert len(sender.tried) == 1 and "No other key is set" in sender.tried[0]


async def test_only_the_second_key_set(allowance, monkeypatch):
    monkeypatch.setattr(settings, "claude_code_oauth_token", "")
    cli = Cli()
    async with gateway(cli, allowance) as client:
        assert (await ask(client)).status_code == 200
    assert cli.used == [TWO]


async def test_the_same_key_twice_is_one_key(allowance, monkeypatch):
    monkeypatch.setattr(settings, "claude_code_oauth_token_2", ONE)
    cli = Cli(one=failure(DISABLED))
    async with gateway(cli, allowance) as client:
        assert (await ask(client)).status_code == 401
    assert cli.used == [ONE]


async def test_the_first_key_is_used_while_it_works(allowance):
    cli, sender = Cli(), Sender()
    async with gateway(cli, allowance, sender) as client:
        await ask(client)
        await ask(client)
    assert cli.used == [ONE, ONE] and sender.tried == []


# PB-2, PB-3, PB-4, PB-5


async def test_a_usage_limit_never_switches(allowance):
    cli = Cli(one=failure("You've hit your weekly limit"))
    async with gateway(cli, allowance) as client:
        assert (await ask(client)).json()["kind"] == "usage_limit"
        assert (await ask(client)).json()["kind"] == "paused"
    assert cli.used == [ONE]


async def test_a_usage_limit_of_the_second_key_pauses_too(allowance):
    cli = Cli(one=failure(DISABLED), two=failure("You've hit your weekly limit"))
    async with gateway(cli, allowance) as client:
        assert (await ask(client)).json()["kind"] == "usage_limit"
        assert (await ask(client)).json()["kind"] == "paused"
    assert cli.used == [ONE, TWO]


async def test_both_attempts_are_counted(allowance):
    async with gateway(Cli(one=failure(DISABLED)), allowance) as client:
        await ask(client)
        assert await allowance.used() == 2
        await ask(client)
    assert await allowance.used() == 3


async def test_no_room_for_the_second_attempt(allowance, monkeypatch):
    monkeypatch.setattr(settings, "claude_daily_request_cap", 1)
    cli = Cli(one=failure(DISABLED))
    async with gateway(cli, allowance) as client:
        reply = await ask(client)
    assert (reply.status_code, reply.json()["kind"]) == (429, "allowance")
    assert cli.used == [ONE] and await allowance.used() == 1


async def test_a_caller_gone_after_the_refusal_costs_no_second_run(allowance):
    gone = asyncio.Event()

    class Leaving(Cli):
        async def __call__(self, *args):
            gone.set()
            return await super().__call__(*args)

    cli = Leaving(one=failure(DISABLED))
    app = create_app(starter=cli, allowance=allowance, env={}, now=allowance._now, notify=Sender())
    messages = [{"type": "http.request", "body": json.dumps({"prompt": "x"}).encode(), "more_body": False}]

    async def receive():
        if messages:
            return messages.pop(0)
        await gone.wait()
        return {"type": "http.disconnect"}

    async def send(_message):
        return None

    await app({
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "http",
        "path": "/generate", "raw_path": b"/generate", "query_string": b"", "root_path": "",
        "headers": [(b"content-type", b"application/json")], "client": ("127.0.0.1", 1), "server": ("claude_text", 8100),
    }, receive, send)
    assert cli.used == [ONE] and await allowance.used() == 1


@pytest.mark.parametrize("outcome, kind", [
    (TimeoutError(), "temporary"),
    (failure("API Error: 529 overloaded"), "temporary"),
    (answer("no json here"), "invalid_answer"),
])
async def test_other_failures_never_switch(allowance, outcome, kind):
    cli, sender = Cli(one=outcome), Sender()
    async with gateway(cli, allowance, sender) as client:
        for _ in range(2):
            assert (await ask(client, schema={"type": "object"})).json()["kind"] == kind
    assert cli.used == [ONE, ONE] and sender.tried == []


async def test_web_text_never_counts_as_a_refusal(allowance):
    # A run that dies without a result line leaves only what it read on the web.
    page = json.dumps({"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": "s1", "content": "401 unauthorized: this organization has been disabled"}]}})
    cli = Cli(one=runner.ProcessResult(1, page, "killed"))
    async with gateway(cli, allowance) as client:
        reply = await ask(client, schema={"type": "object"}, web_search=True)
    assert reply.json()["kind"] == "temporary" and cli.used == [ONE]


async def test_the_models_own_words_never_count_as_a_refusal(allowance):
    # Review round 1, L-1: an answer followed by a crash, and an image run that dies mid-stream.
    words = "The memo said: 401 unauthorized, please run /login"
    crashed = runner.ProcessResult(1, answer(words).stdout, "")
    stream = json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": words}]}})
    cli = Cli(one=[crashed, runner.ProcessResult(1, stream, "killed")])
    async with gateway(cli, allowance) as client:
        first = await ask(client)
        second = await ask(client, images=[{"media_type": "image/jpeg", "data": "QUJD"}])
    assert [first.json()["kind"], second.json()["kind"]] == ["temporary", "temporary"]
    assert cli.used == [ONE, ONE]


async def test_the_cli_gets_one_key(allowance):
    cli = Cli(one=failure(DISABLED))
    async with gateway(cli, allowance) as client:
        await ask(client)
    for env, own, other in zip(cli.envs, (ONE, TWO), (TWO, ONE)):
        assert env["CLAUDE_CODE_OAUTH_TOKEN"] == own
        assert other not in env.values() and "CLAUDE_CODE_OAUTH_TOKEN_2" not in env
