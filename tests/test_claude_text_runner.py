"""Spec 0003 — the claude_text gateway and its CLI runner (AC-1, AC-2, AC-4, AC-7).

The Claude Code CLI is never started: the gateway takes an injected process
starter that answers like `claude -p --output-format json` would.
"""

import asyncio
import json
import signal
import sys
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from services.claude_text import runner
from services.claude_text.main import ApiKeyPresent, create_app
from shared.config import settings
from shared.llm_allowance import Allowance
from shared.models import LlmPause, LlmUsageDay


def answer(result="hello", structured=None, is_error=False, subtype="success", returncode=0, stderr=""):
    payload = {"type": "result", "subtype": subtype, "is_error": is_error, "result": result}
    if structured is not None:
        payload["structured_output"] = structured
    return runner.ProcessResult(returncode, json.dumps(payload), stderr)


class FakeStarter:
    """Stands in for the CLI process; records argv/env and answers in order."""

    def __init__(self, outcomes=(), delay=0.0):
        self.outcomes = list(outcomes)
        self.delay = delay
        self.calls: list[dict] = []
        self.active = 0
        self.max_active = 0

    async def __call__(self, argv, stdin, env, cwd, timeout):
        self.calls.append({"argv": argv, "stdin": stdin, "env": env, "cwd": cwd, "timeout": timeout})
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            if self.delay:
                await asyncio.sleep(self.delay)
            outcome = self.outcomes.pop(0) if self.outcomes else answer()
            if isinstance(outcome, Exception):
                raise outcome
            return outcome
        finally:
            self.active -= 1


class Telegram:
    def __init__(self):
        self.delivered: list[str] = []

    async def __call__(self, text: str) -> bool:
        self.delivered.append(text)
        return True


class Clock:
    def __init__(self):
        self.now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
async def allowance(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "claude_daily_request_cap", 100)
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'gateway.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(LlmUsageDay.__table__.create)
        await conn.run_sync(LlmPause.__table__.create)
    clock = Clock()
    yield Allowance(
        session_factory=async_sessionmaker(engine, expire_on_commit=False), notify=Telegram(), now=clock
    )
    await engine.dispose()


@pytest.fixture
def token(monkeypatch):
    monkeypatch.setattr(settings, "claude_code_oauth_token", "sk-ant-oat01-test")
    monkeypatch.setattr(settings, "claude_text_model", "claude-haiku-5-5")
    monkeypatch.setattr(settings, "claude_max_concurrent", 1)


def gateway(starter, allowance):
    app = create_app(starter=starter, allowance=allowance, env={}, now=allowance._now)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://claude_text")


async def generate(client, **body):
    body.setdefault("prompt", "write something")
    return await client.post("/generate", json=body)


async def test_argv_and_env_use_haiku_and_the_token(token, allowance):
    starter = FakeStarter([answer(structured={"title": "ok"})])
    async with gateway(starter, allowance) as client:
        reply = await generate(client, schema={"type": "object"}, effort="medium", system="Be brief.")
    assert reply.status_code == 200
    assert reply.json()["result"] == {"title": "ok"}

    call = starter.calls[0]
    argv = call["argv"]
    assert argv[:2] == ["claude", "-p"]
    assert argv[argv.index("--model") + 1] == "claude-haiku-5-5"
    assert argv[argv.index("--effort") + 1] == "medium"
    assert argv[argv.index("--tools") + 1] == ""
    assert argv[argv.index("--system-prompt") + 1] == "Be brief."
    assert json.loads(argv[argv.index("--json-schema") + 1]) == {"type": "object"}
    assert "--bare" not in argv
    assert call["stdin"] == b"write something"
    assert call["env"]["CLAUDE_CODE_OAUTH_TOKEN"] == "sk-ant-oat01-test"
    assert call["env"]["MAX_STRUCTURED_OUTPUT_RETRIES"] == "1"

    # the CLI's environment never carries an API key or a base URL, whatever the host has
    env = runner.build_env(
        {"PATH": "/usr/bin", "ANTHROPIC_API_KEY": "sk-ant-api", "ANTHROPIC_BASE_URL": "http://proxy"}, "tok"
    )
    assert "ANTHROPIC_API_KEY" not in env and "ANTHROPIC_BASE_URL" not in env
    assert env["PATH"] == "/usr/bin" and env["CLAUDE_CODE_OAUTH_TOKEN"] == "tok"


async def test_gateway_refuses_to_start_with_an_api_key(token, allowance):
    with pytest.raises(ApiKeyPresent, match="ANTHROPIC_API_KEY"):
        create_app(starter=FakeStarter(), allowance=allowance, env={"ANTHROPIC_API_KEY": "sk-ant-api"})


async def test_missing_token_never_starts_the_cli(token, allowance, monkeypatch):
    monkeypatch.setattr(settings, "claude_code_oauth_token", "")
    starter = FakeStarter()
    async with gateway(starter, allowance) as client:
        reply = await generate(client)
    assert reply.json()["kind"] == "missing_token"
    assert "CLAUDE_CODE_OAUTH_TOKEN" in reply.json()["message"]
    assert starter.calls == []
    assert await allowance.used() == 0


async def test_one_cli_run_at_a_time(token, allowance):
    starter = FakeStarter(delay=0.05)
    async with gateway(starter, allowance) as client:
        replies = await asyncio.gather(generate(client), generate(client), generate(client))
    assert [r.status_code for r in replies] == [200, 200, 200]
    assert len(starter.calls) == 3
    assert starter.max_active == 1


async def test_usage_limit_pauses_until_reset(token, allowance):
    limit = answer(result="You've hit your session limit · resets 3pm (UTC)", is_error=True, subtype="error_during_execution", returncode=1)
    starter = FakeStarter([limit])
    async with gateway(starter, allowance) as client:
        first = await generate(client)
        assert first.status_code == 429 and first.json()["kind"] == "usage_limit"

        second = await generate(client)
        assert second.json()["kind"] == "paused"
        assert len(starter.calls) == 1  # refused without starting the CLI

        alerts = [t for t in allowance._notify.delivered if "usage limit" in t]
        assert len(alerts) == 1 and "2026-12-15 15:00 UTC" in alerts[0]

        allowance._now.now = datetime(2026, 12, 15, 15, 1, tzinfo=timezone.utc)
        third = await generate(client)
        assert third.status_code == 200
    assert await allowance.used() == 2  # the refused request was never handed to the CLI


async def test_usage_limit_without_reset_pauses_one_hour(token, allowance):
    limit = answer(result="You've hit your weekly limit", is_error=True, returncode=1)
    starter = FakeStarter([limit])
    async with gateway(starter, allowance) as client:
        assert (await generate(client)).json()["kind"] == "usage_limit"

        allowance._now.now += timedelta(minutes=59)
        assert (await generate(client)).json()["kind"] == "paused"

        allowance._now.now += timedelta(minutes=2)
        assert (await generate(client)).status_code == 200
    assert len(starter.calls) == 2


def test_reset_time_formats():
    now = datetime(2026, 12, 15, 16, 30, tzinfo=timezone.utc)
    # a time already past today means tomorrow
    assert runner.parse_reset("resets 3pm (UTC)", now) == datetime(2026, 12, 16, 15, 0, tzinfo=timezone.utc)
    assert runner.parse_reset("resets at 5:45 pm", now) == datetime(2026, 12, 15, 17, 45, tzinfo=timezone.utc)
    assert runner.parse_reset("resets 9pm (Europe/Istanbul)", now) == datetime(2026, 12, 15, 18, 0, tzinfo=timezone.utc)
    assert runner.parse_reset("Claude AI usage limit reached|1765900800", now) == datetime(
        2025, 12, 16, 16, 0, tzinfo=timezone.utc
    )
    assert runner.parse_reset("You've hit your weekly limit", now) is None


@pytest.mark.parametrize(
    "outcome, error",
    [
        (answer(result="Invalid API key · Please run /login", is_error=True, returncode=1), runner.SignInFailed),
        # observed live 2026-12-07, CLI 2.1.332 with no token: subtype stays "success", exit 1
        (answer(result="Not logged in · Please run /login", is_error=True, subtype="success", returncode=1),
         runner.SignInFailed),
        (answer(result="OAuth token has expired", is_error=True, returncode=1), runner.SignInFailed),
        # observed live 2026-12-31 (spec 0031)
        (answer(result="Your organization has disabled Claude subscription access for Claude Code", is_error=True,
                returncode=1), runner.SignInFailed),
        (answer(result="API Error: 403 This organization has been disabled.", is_error=True, returncode=1),
         runner.SignInFailed),
        # `-p` wording from code.claude.com/docs/en/errors, read 2026-12-31 (spec 0031, review round 1, M-1)
        (answer(result="Failed to authenticate: OAuth token revoked. Set CLAUDE_CODE_OAUTH_TOKEN to a new token",
                is_error=True, returncode=1), runner.SignInFailed),
        (answer(result="Failed to authenticate: OAuth session ended and could not be refreshed", is_error=True,
                returncode=1), runner.SignInFailed),
        (answer(result="OAuth token revoked", is_error=True, returncode=1), runner.SignInFailed),
        (answer(result="API Error: 401 Invalid authentication credentials", is_error=True, returncode=1),
         runner.SignInFailed),
        (answer(result="Your account does not have access to Claude. Please login again", is_error=True, returncode=1),
         runner.SignInFailed),
        (answer(result="You've hit your session limit", is_error=True, returncode=1), runner.UsageLimit),
        (answer(result="API Error: 529 overloaded", is_error=True, returncode=1), runner.TemporaryFailure),
        (runner.ProcessResult(1, "", "segfault"), runner.TemporaryFailure),
        (answer(result="no json here"), runner.InvalidAnswer),
    ],
)
async def test_outcome_classification(outcome, error):
    starter = FakeStarter([outcome])
    schema = {"type": "object"} if error is runner.InvalidAnswer else None
    with pytest.raises(error):
        await runner.run_once(
            starter, prompt="x", system=None, schema=schema, effort="low", model="claude-haiku-5-5",
            token="tok", timeout=5, now=datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc),
        )


async def test_a_call_past_its_time_limit_is_stopped_as_temporary():
    starter = FakeStarter([asyncio.TimeoutError()])
    with pytest.raises(runner.TemporaryFailure, match="time limit"):
        await runner.run_once(
            starter, prompt="x", system=None, schema=None, effort="low", model="claude-haiku-5-5",
            token="tok", timeout=5, now=datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc),
        )


async def test_a_caller_gone_before_its_turn_costs_nothing(token, allowance):
    # Review round 1, M-1: uvicorn keeps a request running after its client
    # left; when its turn comes the gateway must not count it nor start the CLI.
    starter = FakeStarter()
    app = create_app(starter=starter, allowance=allowance, env={}, now=allowance._now)
    body = json.dumps({"prompt": "x"}).encode()
    messages = [{"type": "http.request", "body": body, "more_body": False}]

    async def receive():
        return messages.pop(0) if messages else {"type": "http.disconnect"}

    sent = []

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST",
        "scheme": "http", "path": "/generate", "raw_path": b"/generate", "query_string": b"",
        "root_path": "", "headers": [(b"content-type", b"application/json")],
        "client": ("127.0.0.1", 1), "server": ("claude_text", 8100),
    }
    await app(scope, receive, send)

    assert starter.calls == []
    assert await allowance.used() == 0
    reply = json.loads(b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body"))
    assert reply["kind"] == "temporary"


async def test_the_real_starter_kills_a_process_past_its_time_limit(monkeypatch):
    # Review round 1, L-3 / round 2, L-1: the real starter, with a harmless
    # stand-in process; the child must be killed, not left running.
    spawned = []
    real_exec = asyncio.create_subprocess_exec

    async def keep(*args, **kwargs):
        proc = await real_exec(*args, **kwargs)
        spawned.append(proc)
        return proc

    monkeypatch.setattr(runner.asyncio, "create_subprocess_exec", keep)
    started = time.monotonic()
    with pytest.raises((asyncio.TimeoutError, TimeoutError)):
        await runner.run_process(
            [sys.executable, "-c", "import time; time.sleep(30)"], b"", {}, ".", 0.5
        )
    assert time.monotonic() - started < 10
    assert spawned[0].returncode == -signal.SIGKILL  # None if it were still alive

    done = await runner.run_process(
        [sys.executable, "-c", "import sys; sys.stdout.write(sys.stdin.read().upper())"], b"ok", {}, ".", 10
    )
    assert done == runner.ProcessResult(0, "OK", "")


async def test_at_the_allowance_the_cli_is_never_started(token, allowance, monkeypatch):
    # VERIFY round 1, G-1 (AC-5): the gateway refuses at the cap before the CLI starts.
    monkeypatch.setattr(settings, "claude_daily_request_cap", 1)
    starter = FakeStarter()
    async with gateway(starter, allowance) as client:
        assert (await generate(client)).status_code == 200
        refused = await generate(client)
    assert refused.status_code == 429
    assert refused.json()["kind"] == "allowance"
    assert "allowance of 1 requests" in refused.json()["message"]
    assert len(starter.calls) == 1
    assert await allowance.used() == 1


async def test_stream_json_runs_with_images():
    # Spec 0005 / review round 1, L-3: the image path reads the LAST result
    # event, ignores other lines, and classifies failures like the text path.
    def run_with(stdout, returncode=0):
        starter = FakeStarter([runner.ProcessResult(returncode, stdout, "")])
        return starter, runner.run_once(
            starter, prompt="look", system=None, schema={"type": "object"}, effort="low",
            model="claude-haiku-5-5", token="tok", timeout=5,
            now=datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc),
            images=[{"media_type": "image/jpeg", "data": "QUJD"}],
        )

    lines = [
        json.dumps({"type": "system", "subtype": "init"}),
        "not json at all",
        json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "",
                    "structured_output": {"passes": False}}),
        json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "",
                    "structured_output": {"passes": True}}),
    ]
    starter, call = run_with("\n".join(lines))
    assert await call == {"passes": True}
    argv = starter.calls[0]["argv"]
    assert argv[argv.index("--input-format") + 1] == "stream-json" and "--verbose" in argv
    message = json.loads(starter.calls[0]["stdin"])
    assert message["message"]["content"][0]["source"] == {"type": "base64", "media_type": "image/jpeg", "data": "QUJD"}

    _, call = run_with(json.dumps({"type": "system"}))  # no result event at all
    with pytest.raises(runner.TemporaryFailure):
        await call
    _, call = run_with(json.dumps({"type": "result", "is_error": True, "result": "Not logged in · Please run /login"}), 1)
    with pytest.raises(runner.SignInFailed):
        await call


async def test_bad_images_are_refused_before_counting(token, allowance):
    # Review round 1, L-4.
    starter = FakeStarter()
    async with gateway(starter, allowance) as client:
        for images in (
            [{"media_type": "application/pdf", "data": "QUJD"}],
            [{"media_type": "image/jpeg"}],
            [{"media_type": "image/jpeg", "data": ""}],
            [{"media_type": "image/jpeg", "data": "QUJD"}] * 5,
        ):
            reply = await generate(client, images=images)
            assert reply.status_code == 422, images
    assert starter.calls == [] and await allowance.used() == 0


async def test_one_image_per_request(token, allowance):
    # Review round 2, L-2: two large images could pass per-image limits and
    # still overflow the CLI's stdin after being counted.
    starter = FakeStarter()
    async with gateway(starter, allowance) as client:
        reply = await generate(client, images=[{"media_type": "image/jpeg", "data": "QUJD"}] * 2)
    assert reply.status_code == 422
    assert starter.calls == [] and await allowance.used() == 0
