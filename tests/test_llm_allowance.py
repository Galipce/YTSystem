"""Spec 0003 — the daily request allowance on the subscription path (AC-5, AC-6).

Hermetic: an SQLite file stands in for Postgres, as in tests/test_llm_spend.py.
"""

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from shared.config import settings
from shared.llm_allowance import Allowance, AllowanceExhausted, SubscriptionPaused
from shared.models import LlmPause, LlmUsageDay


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
    def __init__(self, day=15):
        self.now = datetime(2026, 12, day, 12, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
async def session_factory(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'allowance.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(LlmUsageDay.__table__.create)
        await conn.run_sync(LlmPause.__table__.create)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture
def cap(monkeypatch):
    def set_cap(value: int) -> None:
        monkeypatch.setattr(settings, "claude_daily_request_cap", value)

    set_cap(10)
    return set_cap


def eighty(telegram: Telegram) -> list[str]:
    return [t for t in telegram.delivered if "80%" in t]


def used_up(telegram: Telegram) -> list[str]:
    return [t for t in telegram.delivered if "allowance used up" in t]


async def test_allowance_alerts_and_refusal(session_factory, cap):
    telegram = Telegram()
    allowance = Allowance(session_factory=session_factory, notify=telegram, now=Clock())

    for _ in range(7):
        await allowance.ensure_open()
        await allowance.count()
    assert telegram.attempts == []

    await allowance.count()  # 8 of 10 = 80%
    assert len(eighty(telegram)) == 1
    await allowance.count()
    await allowance.count()  # 10 of 10
    assert len(eighty(telegram)) == 1
    assert len(used_up(telegram)) == 1

    for _ in range(2):
        with pytest.raises(AllowanceExhausted, match=r"allowance of 10 requests"):
            await allowance.ensure_open()
    assert len(used_up(telegram)) == 1
    assert await allowance.used() == 10


async def test_alert_once_concurrently_and_retried(session_factory, cap):
    telegram = Telegram()
    allowance = Allowance(session_factory=session_factory, notify=telegram, now=Clock())
    for _ in range(7):
        await allowance.count()
    # requests 8 and 9 cross 80% at the same moment
    await asyncio.gather(allowance.count(), allowance.count())
    assert len(eighty(telegram)) == 1
    assert len(telegram.attempts) == 1

    unreachable = Telegram(results=[False])
    other_day = Allowance(session_factory=session_factory, notify=unreachable, now=Clock(day=16))
    for _ in range(8):
        await other_day.count()  # the 8th crosses 80%, Telegram unreachable
    assert unreachable.delivered == []
    await other_day.count()  # the next request delivers it
    assert len(eighty(unreachable)) == 1
    assert len(unreachable.attempts) == 2


async def test_count_survives_restart(session_factory, cap):
    first = Allowance(session_factory=session_factory, notify=Telegram(), now=Clock())
    for _ in range(3):
        await first.count()
    restarted = Allowance(session_factory=session_factory, notify=Telegram(), now=Clock())
    assert await restarted.used() == 3
    assert await restarted.count() == 4


async def test_new_day_and_raised_allowance_reopen(session_factory, cap):
    cap(2)
    telegram = Telegram()
    clock = Clock()
    allowance = Allowance(session_factory=session_factory, notify=telegram, now=clock)
    await allowance.count()
    await allowance.count()
    with pytest.raises(AllowanceExhausted):
        await allowance.ensure_open()

    cap(5)  # the owner raises the allowance: the alerts re-arm for the new one
    await allowance.ensure_open()
    await allowance.count()  # 3 of 5
    assert len(eighty(telegram)) == 1
    await allowance.count()  # 4 of 5 = 80%
    assert len(eighty(telegram)) == 2
    await allowance.count()  # 5 of 5
    assert len(used_up(telegram)) == 2
    with pytest.raises(AllowanceExhausted, match=r"allowance of 5 requests"):
        await allowance.ensure_open()
    assert len(used_up(telegram)) == 2

    cap(2)
    clock.now = datetime(2026, 12, 16, 0, 0, tzinfo=timezone.utc)  # next UTC day
    assert await allowance.used() == 0
    await allowance.ensure_open()
    await allowance.count()
    await allowance.count()
    with pytest.raises(AllowanceExhausted):
        await allowance.ensure_open()
    assert len(eighty(telegram)) == 3
    assert len(used_up(telegram)) == 3


async def test_a_failed_pause_alert_is_sent_by_the_next_refused_request(session_factory, cap):
    # Review round 1, L-1: the reset-time alert must not be lost when Telegram
    # is unreachable at the moment the usage limit is hit.
    telegram = Telegram(results=[False])
    clock = Clock()
    allowance = Allowance(session_factory=session_factory, notify=telegram, now=clock)
    await allowance.pause(clock.now + timedelta(hours=2), "You've hit your session limit")
    assert telegram.delivered == []

    for _ in range(2):
        with pytest.raises(SubscriptionPaused, match="14:00 UTC"):
            await allowance.ensure_open()
    paused = [t for t in telegram.delivered if "usage limit" in t]
    assert len(paused) == 1 and "2026-12-15 14:00 UTC" in paused[0]
    assert len(telegram.attempts) == 2
