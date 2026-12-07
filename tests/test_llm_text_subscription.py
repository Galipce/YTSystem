"""Spec 0003 — the pipeline's text client on the subscription path (AC-1, AC-3, AC-8, AC-9).

The client talks to the real claude_text app in-process (ASGI transport); the
CLI under it is a fake. Every other text transport is a tripwire.
"""

import json
from datetime import datetime, timezone

import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from services.claude_text import runner
from services.claude_text.main import create_app
from shared import llm_client as llm_module
from shared import llm_spend
from shared.config import settings
from shared.llm_allowance import Allowance
from shared.llm_client import ClaudeCodeRefused, LLMClient
from shared.models import LlmPause, LlmUsageDay

SCHEMA = {
    "type": "object",
    "properties": {"title": {"type": "string"}},
    "required": ["title"],
    "additionalProperties": False,
}


def answer(result="", structured=None, is_error=False, returncode=0, stderr=""):
    payload = {"type": "result", "subtype": "error" if is_error else "success", "is_error": is_error, "result": result}
    if structured is not None:
        payload["structured_output"] = structured
    return runner.ProcessResult(returncode, json.dumps(payload), stderr)


class FakeStarter:
    def __init__(self, outcomes=()):
        self.outcomes = list(outcomes)
        self.calls: list[dict] = []

    async def __call__(self, argv, stdin, env, cwd, timeout):
        self.calls.append({"argv": argv, "env": env})
        outcome = self.outcomes.pop(0) if self.outcomes else answer(structured={"title": "ok"})
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def flag(self, call: int, name: str) -> str:
        argv = self.calls[call]["argv"]
        return argv[argv.index(name) + 1]


class Telegram:
    async def __call__(self, text: str) -> bool:
        return True


@pytest.fixture
async def allowance(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "claude_daily_request_cap", 100)
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'sub.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(LlmUsageDay.__table__.create)
        await conn.run_sync(LlmPause.__table__.create)
    yield Allowance(
        session_factory=async_sessionmaker(engine, expire_on_commit=False),
        notify=Telegram(),
        now=lambda: datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc),
    )
    await engine.dispose()


@pytest.fixture
def subscription(monkeypatch):
    """Subscription settings, with the API, proxy and NVIDIA keys all still present."""
    monkeypatch.setattr(settings, "text_provider", "claude_code")
    monkeypatch.setattr(settings, "claude_text_model", "claude-haiku-5-5")
    monkeypatch.setattr(settings, "claude_code_oauth_token", "sk-ant-oat01-test")
    monkeypatch.setattr(settings, "claude_max_concurrent", 1)
    monkeypatch.setattr(settings, "anthropic_api_key", "sk-ant-test")
    monkeypatch.setattr(settings, "anthropic_base_url", "http://free-claude-code:8082")
    monkeypatch.setattr(settings, "anthropic_proxy_api_key", "proxy-token")
    monkeypatch.setattr(settings, "nvidia_api_key", "nvapi-test")

    def tripwire(*args, **kwargs):
        raise AssertionError("a text transport other than the subscription gateway was used")

    monkeypatch.setattr(llm_module, "NvidiaDirectClient", tripwire)
    monkeypatch.setattr(LLMClient, "_generate_json_routed", tripwire)
    monkeypatch.setattr(LLMClient, "_generate_json_direct", tripwire)
    monkeypatch.setattr(LLMClient, "_claude_create", tripwire)  # the API path (spec 0002)
    monkeypatch.setattr(llm_spend.SpendLedger, "ensure_open", tripwire)
    monkeypatch.setattr(llm_spend.SpendLedger, "add", tripwire)

    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(llm_module.asyncio, "sleep", no_sleep)


def client_for(starter: FakeStarter, allowance: Allowance) -> LLMClient:
    app = create_app(starter=starter, allowance=allowance, env={}, now=allowance._now)
    client = LLMClient()
    client._claude_code_transport = httpx.ASGITransport(app=app)
    return client


async def test_subscription_path_reaches_only_the_cli(subscription, allowance):
    starter = FakeStarter()
    client = client_for(starter, allowance)

    assert await client.generate_json(prompt="write the script", schema=SCHEMA, effort="medium") == {"title": "ok"}
    assert await client.generate_json(prompt="write the metadata", schema=SCHEMA) == {"title": "ok"}
    assert await client.generate_json(prompt="translate the title", schema=SCHEMA) == {"title": "ok"}

    assert [starter.flag(i, "--model") for i in range(3)] == ["claude-haiku-5-5"] * 3
    assert [starter.flag(i, "--effort") for i in range(3)] == ["medium", "low", "low"]
    assert all(c["env"]["CLAUDE_CODE_OAUTH_TOKEN"] == "sk-ant-oat01-test" for c in starter.calls)
    assert all("ANTHROPIC_API_KEY" not in c["env"] for c in starter.calls)

    starter.outcomes = [answer(result="plain text")]
    assert await client.generate(prompt="say hi") == "plain text"
    assert "--json-schema" not in starter.calls[-1]["argv"]


async def test_json_task_two_attempts_then_fail(subscription, allowance):
    unparsable = answer(result="I think the title is ok")  # no structured_output
    starter = FakeStarter([unparsable, unparsable])
    with pytest.raises(ValueError):
        await client_for(starter, allowance).generate_json(prompt="x", schema=SCHEMA)
    assert len(starter.calls) == 2
    assert await allowance.used() == 2  # every attempt counts, retries included (requirement 5)

    starter = FakeStarter([unparsable, answer(structured={"title": "second"})])
    assert await client_for(starter, allowance).generate_json(prompt="x", schema=SCHEMA) == {"title": "second"}
    assert await allowance.used() == 4

    missing_key = answer(structured={"name": "no title"})
    starter = FakeStarter([missing_key, missing_key])
    with pytest.raises(ValueError, match="title"):
        await client_for(starter, allowance).generate_json(prompt="x", schema=SCHEMA)
    assert len(starter.calls) == 2


async def test_sign_in_failure_not_retried_temporary_retried(subscription, allowance):
    expired = answer(result="OAuth token has expired · Please run /login", is_error=True, returncode=1)
    starter = FakeStarter([expired])
    with pytest.raises(ClaudeCodeRefused, match="setup-token"):
        await client_for(starter, allowance).generate_json(prompt="x", schema=SCHEMA)
    assert len(starter.calls) == 1

    for temporary in (
        runner.ProcessResult(1, "", "Segmentation fault"),
        answer(result="API Error: 529 overloaded", is_error=True, returncode=1),
        TimeoutError(),
    ):
        before = await allowance.used()
        starter = FakeStarter([temporary, answer(structured={"title": "ok"})])
        assert await client_for(starter, allowance).generate_json(prompt="x", schema=SCHEMA) == {"title": "ok"}
        assert len(starter.calls) == 2
        assert await allowance.used() == before + 2  # the failed attempt counted too


async def test_api_path_unchanged_and_ledger_untouched(subscription, allowance, monkeypatch):
    # On the subscription path the monthly ledger is a tripwire (fixture) and is never touched.
    starter = FakeStarter()
    await client_for(starter, allowance).generate_json(prompt="x", schema=SCHEMA)

    # Back on the API path, requests go through spec 0002's ledgered call, not the gateway.
    monkeypatch.setattr(settings, "text_provider", "anthropic")
    seen = []

    async def api_create(self, **request):
        seen.append(request)
        raise RuntimeError("api path reached")

    async def no_gateway(*args, **kwargs):
        raise AssertionError("the gateway was used on the API path")

    monkeypatch.setattr(LLMClient, "_claude_create", api_create)
    monkeypatch.setattr(LLMClient, "_claude_code_once", no_gateway)
    with pytest.raises(RuntimeError, match="api path reached"):
        await LLMClient().generate_json(prompt="x", schema=SCHEMA)
    assert len(seen) == 1


async def test_usage_limit_fails_at_once_without_a_second_attempt(subscription, allowance):
    # VERIFY round 1, G-2 (AC-7): the client does not retry a usage limit.
    attempts = []
    limit = answer(result="You've hit your session limit · resets 3pm (UTC)", is_error=True, returncode=1)
    starter = FakeStarter([limit])
    client = client_for(starter, allowance)
    real_once = client._claude_code_once

    async def counted(*args, **kwargs):
        attempts.append(args)
        return await real_once(*args, **kwargs)

    client._claude_code_once = counted
    with pytest.raises(ClaudeCodeRefused) as refused:
        await client.generate_json(prompt="x", schema=SCHEMA)
    assert refused.value.kind == "usage_limit"
    assert len(attempts) == 1
    assert len(starter.calls) == 1
