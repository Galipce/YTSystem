"""Spec 0002 — the monthly Anthropic spend ledger (AC-3, AC-4, AC-6).

Hermetic: an SQLite file stands in for Postgres (plan 0002, Risks). The
ledger only uses single-statement UPDATE ... RETURNING / INSERT, which both
databases run atomically on one row.
"""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from shared import llm_spend
from shared.config import settings
from shared.llm_spend import SpendCapReached, SpendLedger, cost_usd
from shared.models import LlmSpendMonth


def usage(input_tokens=0, output_tokens=0, cache_write=0, cache_read=0):
    return SimpleNamespace(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cache_creation_input_tokens=cache_write,
        cache_read_input_tokens=cache_read,
    )


class Telegram:
    """Records every send attempt; answers from `results` (default: delivered)."""

    def __init__(self, results=()):
        self.results = list(results)
        self.attempts: list[str] = []
        self.delivered: list[str] = []

    async def __call__(self, text: str) -> bool:
        self.attempts.append(text)
        ok = self.results.pop(0) if self.results else True
        if ok:
            self.delivered.append(text)
        return ok


class Clock:
    def __init__(self, year=2026, month=12):
        self.now = datetime(year, month, 15, 12, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
async def session_factory(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'spend.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(LlmSpendMonth.__table__.create)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture
def cap(monkeypatch):
    def set_cap(value: float) -> None:
        monkeypatch.setattr(settings, "anthropic_monthly_cap_usd", value)

    set_cap(10.0)
    return set_cap


def seventy(telegram: Telegram) -> list[str]:
    return [t for t in telegram.delivered if "70%" in t]


def at_cap(telegram: Telegram) -> list[str]:
    return [t for t in telegram.delivered if "cap reached" in t]


def test_cost_uses_the_short_and_the_long_prompt_tier():
    # <= 100K prompt tokens: $0.10 in / $0.50 out per MTok
    assert cost_usd("claude-haiku-5-5", usage(1_000, 2_000)) == Decimal("0.0011")
    # > 100K: the whole request moves to $0.50 / $2.50
    assert cost_usd("claude-haiku-5-5", usage(150_000, 1_000)) == Decimal("0.0775")
    # cached prompt tokens count at the full input price and toward the tier
    assert cost_usd("claude-haiku-5-5", usage(60_000, 0, cache_write=30_000, cache_read=20_000)) == Decimal("0.055")


def test_tier_boundary_and_rounding_direction():
    # Verify: AC-3 boundaries. Exactly 100K prompt tokens is still the short tier.
    assert cost_usd("claude-haiku-5-5", usage(100_000, 0)) == Decimal("0.01")
    assert cost_usd("claude-haiku-5-5", usage(100_001, 0)) == Decimal("0.050001")  # 0.0500005, rounded up
    # $0.0000006 is rounded up, never down: the total must not under-state the bill.
    assert cost_usd("claude-haiku-5-5", usage(1, 1)) == Decimal("0.000001")


def test_an_unpriced_model_is_refused():
    with pytest.raises(llm_spend.UnpricedModel):
        cost_usd("claude-sonnet-5-5", usage(1, 1))


async def test_cost_is_added_per_tier_and_survives_restart(session_factory, cap):
    ledger = SpendLedger(session_factory=session_factory, notify=Telegram(), now=Clock())
    await ledger.add(cost_usd("claude-haiku-5-5", usage(1_000, 2_000)))
    await ledger.add(cost_usd("claude-haiku-5-5", usage(150_000, 1_000)))
    assert await ledger.total() == Decimal("0.0786")

    restarted = SpendLedger(session_factory=session_factory, notify=Telegram(), now=Clock())
    assert await restarted.total() == Decimal("0.0786")


async def test_seventy_percent_alert_once_even_concurrently(session_factory, cap):
    telegram = Telegram()
    ledger = SpendLedger(session_factory=session_factory, notify=telegram, now=Clock())
    await ledger.add(Decimal("6.00"))
    assert telegram.attempts == []

    # both cross 70% of $10 at the same moment
    await asyncio.gather(ledger.add(Decimal("1.50")), ledger.add(Decimal("1.50")))
    await ledger.add(Decimal("0.10"))

    assert len(seventy(telegram)) == 1
    assert len(telegram.attempts) == 1


async def test_failed_alert_is_retried_on_next_request(session_factory, cap):
    telegram = Telegram(results=[False])
    ledger = SpendLedger(session_factory=session_factory, notify=telegram, now=Clock())

    await ledger.add(Decimal("7.50"))   # crosses 70%, Telegram unreachable
    assert telegram.delivered == []
    await ledger.add(Decimal("0.10"))   # next request delivers it
    await ledger.add(Decimal("0.10"))   # and it is not sent again

    assert len(telegram.attempts) == 2
    assert len(seventy(telegram)) == 1


async def test_new_month_and_raised_cap_reopen(session_factory, cap):
    cap(1.0)
    telegram = Telegram()
    clock = Clock(2026, 12)
    ledger = SpendLedger(session_factory=session_factory, notify=telegram, now=clock)

    await ledger.add(Decimal("1.00"))
    for _ in range(2):
        with pytest.raises(SpendCapReached, match=r"\$1\.00"):
            await ledger.ensure_open()
    assert len(at_cap(telegram)) == 1

    cap(5.0)  # owner raises the ceiling
    await ledger.ensure_open()

    clock.now = datetime(2027, 1, 1, 0, 0, tzinfo=timezone.utc)
    assert await ledger.total() == Decimal("0")
    cap(1.0)
    await ledger.add(Decimal("1.00"))
    with pytest.raises(SpendCapReached):
        await ledger.ensure_open()
    assert len(seventy(telegram)) == 2
    assert len(at_cap(telegram)) == 2


async def test_a_cancelled_alert_send_is_retried_later(session_factory, cap):
    # Review round 1, L-3: a job timeout during the Telegram call must not
    # leave the alert marked as sent.
    class Hanging(Telegram):
        def __init__(self):
            super().__init__()
            self.hang = True

        async def __call__(self, text):
            if self.hang:
                self.hang = False
                self.attempts.append(text)
                await asyncio.sleep(3600)
            return await super().__call__(text)

    telegram = Hanging()
    ledger = SpendLedger(session_factory=session_factory, notify=telegram, now=Clock())
    task = asyncio.create_task(ledger.add(Decimal("7.50")))
    while not telegram.attempts:
        await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    await ledger.add(Decimal("0.10"))
    assert len(seventy(telegram)) == 1
