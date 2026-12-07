"""Spec 0002 — production text on Claude Haiku 5.5 (AC-1, AC-2, AC-3, AC-5, AC-7, AC-8).

No network: the Anthropic client is a fake, and every non-Claude transport
(the free-model proxy, build.nvidia.com) is replaced by a tripwire that fails
the test if it is touched.
"""

import ast
import json
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import anthropic
import httpx2
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from shared import llm_client as llm_module
from shared.config import settings
from shared.llm_client import LLMClient
from shared.llm_spend import SpendCapReached, SpendLedger
from shared.models import LlmSpendMonth

SCHEMA = {
    "type": "object",
    "properties": {"title": {"type": "string"}},
    "required": ["title"],
    "additionalProperties": False,
}
REPO = Path(__file__).resolve().parents[1]


def reply(text='{"title": "ok"}', input_tokens=1_000, output_tokens=2_000, stop_reason="end_turn"):
    return SimpleNamespace(
        content=[SimpleNamespace(type="text", text=text)],
        usage=SimpleNamespace(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cache_creation_input_tokens=0,
            cache_read_input_tokens=0,
        ),
        stop_reason=stop_reason,
    )


def api_error(cls, status, message="error"):
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    return cls(message, response=httpx2.Response(status, request=request), body=None)


class FakeMessages:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls: list[dict] = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class FakeAnthropic:
    def __init__(self, outcomes=()):
        self.messages = FakeMessages(outcomes or [reply()])


class Telegram:
    def __init__(self):
        self.delivered: list[str] = []

    async def __call__(self, text: str) -> bool:
        self.delivered.append(text)
        return True


@pytest.fixture
async def ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "anthropic_monthly_cap_usd", 15.0)
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'spend.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(LlmSpendMonth.__table__.create)
    yield SpendLedger(session_factory=async_sessionmaker(engine, expire_on_commit=False), notify=Telegram())
    await engine.dispose()


@pytest.fixture
def production(monkeypatch):
    """Production settings, with the legacy proxy and NVIDIA keys still present."""
    monkeypatch.setattr(settings, "text_provider", "anthropic")
    monkeypatch.setattr(settings, "claude_text_model", "claude-haiku-5-5")
    monkeypatch.setattr(settings, "anthropic_api_key", "sk-ant-test")
    monkeypatch.setattr(settings, "anthropic_base_url", "http://free-claude-code:8082")
    monkeypatch.setattr(settings, "anthropic_proxy_api_key", "proxy-token")
    monkeypatch.setattr(settings, "nvidia_api_key", "nvapi-test")

    def tripwire(*args, **kwargs):
        raise AssertionError("a non-Claude text transport was used")

    monkeypatch.setattr(llm_module, "NvidiaDirectClient", tripwire)
    monkeypatch.setattr(LLMClient, "_generate_json_routed", tripwire)
    monkeypatch.setattr(LLMClient, "_generate_json_direct", tripwire)

    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(llm_module.asyncio, "sleep", no_sleep)


def client_with(fake: FakeAnthropic, ledger: SpendLedger) -> LLMClient:
    client = LLMClient()
    client._text_client = fake
    client._spend = ledger
    return client


async def test_anthropic_provider_sends_text_to_haiku_only(production, ledger):
    fake = FakeAnthropic([reply(), reply(), reply()])
    client = client_with(fake, ledger)

    for prompt in ("write the script", "write the metadata", "translate the title"):
        assert await client.generate_json(prompt=prompt, schema=SCHEMA) == {"title": "ok"}

    assert [c["model"] for c in fake.messages.calls] == ["claude-haiku-5-5"] * 3

    # the real client goes to Anthropic itself, not to ANTHROPIC_BASE_URL's proxy
    real, model = LLMClient()._claude_text()
    assert str(real.base_url).startswith("https://api.anthropic.com")
    assert model == "claude-haiku-5-5"


async def test_json_tasks_use_low_effort_and_script_gen_medium(production, ledger):
    fake = FakeAnthropic([reply()])
    await client_with(fake, ledger).generate_json(prompt="metadata", schema=SCHEMA)
    assert fake.messages.calls[0]["output_config"]["effort"] == "low"

    tree = ast.parse((REPO / "services/script_gen/generator.py").read_text(encoding="utf-8"))
    calls = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "generate_json"
    ]
    assert calls, "script_gen no longer calls generate_json - update this test"
    for call in calls:
        efforts = [k.value.value for k in call.keywords if k.arg == "effort"]
        assert efforts == ["medium"], f"script_gen line {call.lineno} must ask for medium effort"


async def test_rejected_answer_is_still_counted(production, ledger):
    # Both answers are billed by Anthropic even though neither parses.
    fake = FakeAnthropic([reply("not json"), reply("still not json")])
    with pytest.raises(json.JSONDecodeError):
        await client_with(fake, ledger).generate_json(prompt="x", schema=SCHEMA)
    assert len(fake.messages.calls) == 2
    # 1,000 in + 2,000 out at $0.10 / $0.50 per MTok = $0.0011 each
    assert await ledger.total() == Decimal("0.0022")


async def test_request_over_cap_is_refused_without_calling_anthropic(production, ledger, monkeypatch):
    monkeypatch.setattr(settings, "anthropic_monthly_cap_usd", 1.0)

    # Spent above the cap (in-flight overshoot), so the message can only show
    # $1.00 by naming the ceiling itself (verify: AC-5 gap).
    await ledger.add(Decimal("1.25"))
    fake = FakeAnthropic([reply()])
    client = client_with(fake, ledger)

    for _ in range(2):
        with pytest.raises(SpendCapReached, match=r"cap \$1\.00\b"):
            await client.generate_json(prompt="x", schema=SCHEMA)

    assert fake.messages.calls == []
    assert len([t for t in ledger._notify.delivered if "cap reached" in t]) == 1


@pytest.mark.parametrize(
    "error",
    [
        api_error(anthropic.BadRequestError, 400, "Your credit balance is too low to access the Anthropic API."),
        api_error(anthropic.AuthenticationError, 401, "invalid x-api-key"),
        api_error(anthropic.BadRequestError, 400, "invalid_request_error: max_tokens"),
        api_error(anthropic.PaymentRequiredError, 402, "billing unavailable"),
        api_error(anthropic.RequestTooLargeError, 413, "request_too_large"),
        api_error(anthropic.UnprocessableEntityError, 422, "unprocessable"),
        api_error(anthropic.EnforcedSpendLimitReachedError, 429, "spend limit reached"),
    ],
    ids=["no-credit", "bad-key", "invalid-request", "402", "413", "422", "spend-limit-429"],
)
async def test_permanent_errors_fail_once_transient_are_retried(production, ledger, error):
    fake = FakeAnthropic([error, reply()])
    with pytest.raises(type(error)):
        await client_with(fake, ledger).generate_json(prompt="x", schema=SCHEMA)
    assert len(fake.messages.calls) == 1


@pytest.mark.parametrize(
    "error",
    [
        api_error(anthropic.RateLimitError, 429, "rate_limit_error"),
        api_error(anthropic.InternalServerError, 529, "overloaded_error"),
        anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages")),
    ],
    ids=["rate-limit", "overloaded", "connection"],
)
async def test_transient_errors_are_retried(production, ledger, error):
    fake = FakeAnthropic([error, reply()])
    assert await client_with(fake, ledger).generate_json(prompt="x", schema=SCHEMA) == {"title": "ok"}
    assert len(fake.messages.calls) == 2


async def test_missing_key_fails_before_any_request(production, ledger, monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", "")
    client = LLMClient()
    client._spend = ledger
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        await client.generate_json(prompt="x", schema=SCHEMA)
    assert client._text_client is None  # no client built, nothing sent anywhere
    assert await ledger.total() == 0


@pytest.mark.parametrize("value", ["Anthropic", "claude", "anthropic ", ""])
def test_a_mistyped_text_provider_fails_at_startup(value):
    # Review round 1, M-1: a typo must not silently keep production on the
    # proxy / build.nvidia.com.
    from pydantic import ValidationError

    from shared.config import Settings

    with pytest.raises(ValidationError):
        Settings(text_provider=value)


async def test_a_ledger_failure_after_the_answer_does_not_resend(production, ledger, monkeypatch):
    # Review round 1, L-2: the answer is already paid for.
    async def broken_add(cost):
        raise ConnectionError("database went away")

    monkeypatch.setattr(ledger, "add", broken_add)
    fake = FakeAnthropic([reply(), reply()])
    assert await client_with(fake, ledger).generate_json(prompt="x", schema=SCHEMA) == {"title": "ok"}
    assert len(fake.messages.calls) == 1
