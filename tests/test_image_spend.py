"""Spec 0023 — the monthly image-model ledger (AC-6 one cap message a day, AC-7 stops at the cap).

Hermetic: an SQLite file stands in for Postgres (as tests/test_llm_spend.py); the ledger only
uses single-row statements, which both databases run atomically.
"""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from shared.config import settings
from shared.image_client import ImageCapReached, ImageUnavailable
from shared.image_spend import ImageSpendLedger
from shared.models import ImageSpendMonth


class Telegram:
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
    def __init__(self, year=2026, month=12, day=15, hour=12):
        self.now = datetime(year, month, day, hour, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
async def session_factory(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'images.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(ImageSpendMonth.__table__.create)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture
def cap(monkeypatch):
    def set_cap(value: float) -> None:
        monkeypatch.setattr(settings, "image_monthly_cap_usd", value)

    set_cap(10.0)
    return set_cap


def cap_messages(telegram: Telegram) -> list[str]:
    return [t for t in telegram.delivered if "cap reached" in t]


def test_the_default_cap_is_ten_dollars():
    assert type(settings).model_fields["image_monthly_cap_usd"].default == 10.0


async def test_reservations_add_up_and_survive_restart(session_factory, cap):
    ledger = ImageSpendLedger(session_factory=session_factory, notify=Telegram(), now=Clock())
    await ledger.reserve(Decimal("0.0356"))
    await ledger.reserve(Decimal("0.0356"))
    restarted = ImageSpendLedger(session_factory=session_factory, notify=Telegram(), now=Clock())
    assert await restarted.total() == Decimal("0.0712")


async def test_spend_stops_at_the_cap_and_never_passes_it(session_factory, cap):
    # Verify: AC-7 boundary. $1 cap, $0.30 images: three fit ($0.90), the fourth would pass.
    cap(1.0)
    ledger = ImageSpendLedger(session_factory=session_factory, notify=Telegram(), now=Clock())
    for _ in range(3):
        await ledger.reserve(Decimal("0.30"))
    with pytest.raises(ImageCapReached):
        await ledger.reserve(Decimal("0.30"))
    # an image that exactly fills the cap is still allowed
    assert await ledger.reserve(Decimal("0.10")) == Decimal("1.00")
    with pytest.raises(ImageCapReached):
        await ledger.reserve(Decimal("0.000001"))
    assert await ledger.total() == Decimal("1.00")


async def test_concurrent_reservations_cannot_both_take_the_last_dollar(session_factory, cap):
    cap(1.0)
    ledger = ImageSpendLedger(session_factory=session_factory, notify=Telegram(), now=Clock())
    await ledger.reserve(Decimal("0.40"))
    results = await asyncio.gather(
        *(ledger.reserve(Decimal("0.40")) for _ in range(3)), return_exceptions=True
    )
    assert sum(1 for r in results if isinstance(r, ImageCapReached)) == 2
    assert await ledger.total() == Decimal("0.80")


async def test_cap_reached_is_an_image_unavailable(session_factory, cap):
    # thumbnail_gen catches ImageUnavailable to make a fallback (AC-6)
    cap(0.01)
    ledger = ImageSpendLedger(session_factory=session_factory, notify=Telegram(), now=Clock())
    with pytest.raises(ImageUnavailable):
        await ledger.reserve(Decimal("0.05"))


async def test_refund_gives_a_reservation_back(session_factory, cap):
    ledger = ImageSpendLedger(session_factory=session_factory, notify=Telegram(), now=Clock())
    await ledger.reserve(Decimal("0.04"))
    await ledger.reserve(Decimal("0.04"))
    await ledger.refund(Decimal("0.04"))
    assert await ledger.total() == Decimal("0.04")


async def test_a_refund_after_midnight_goes_back_to_the_month_it_was_booked_to(session_factory, cap):
    """Review r1, Info-3a: reserved at 23:59 UTC on the last day, refunded after midnight."""
    clock = Clock(month=11, day=30, hour=23)
    ledger = ImageSpendLedger(session_factory=session_factory, notify=Telegram(), now=clock)
    month = ledger.current_month()
    await ledger.reserve(Decimal("0.04"), month)
    await ledger.reserve(Decimal("0.04"), month)
    clock.now = datetime(2026, 12, 1, 0, 1, tzinfo=timezone.utc)
    await ledger.reserve(Decimal("0.04"))  # the new month's first image
    await ledger.refund(Decimal("0.04"), month)
    assert await ledger.total() == Decimal("0.04")  # the new month keeps its own image
    clock.now = datetime(2026, 11, 30, 23, 30, tzinfo=timezone.utc)
    assert await ledger.total() == Decimal("0.04")  # November gave one back


async def test_a_reached_cap_sends_one_message_a_day(session_factory, cap):
    # Verify: AC-6 — many refused images on one day, one message; the next day one more.
    cap(0.10)
    telegram = Telegram()
    clock = Clock(day=15, hour=1)
    ledger = ImageSpendLedger(session_factory=session_factory, notify=telegram, now=clock)
    await ledger.reserve(Decimal("0.10"))
    for hour in (1, 9, 23):
        clock.now = datetime(2026, 12, 15, hour, 0, tzinfo=timezone.utc)
        for _ in range(3):
            with pytest.raises(ImageCapReached):
                await ledger.reserve(Decimal("0.04"))
    assert len(cap_messages(telegram)) == 1
    assert "Production continues" in cap_messages(telegram)[0]

    clock.now = datetime(2026, 12, 16, 0, 5, tzinfo=timezone.utc)
    with pytest.raises(ImageCapReached):
        await ledger.reserve(Decimal("0.04"))
    with pytest.raises(ImageCapReached):
        await ledger.reserve(Decimal("0.04"))
    assert len(cap_messages(telegram)) == 2


async def test_an_undelivered_cap_message_is_tried_again(session_factory, cap):
    cap(0.10)
    telegram = Telegram(results=[False])
    ledger = ImageSpendLedger(session_factory=session_factory, notify=telegram, now=Clock())
    await ledger.reserve(Decimal("0.10"))
    for _ in range(3):
        with pytest.raises(ImageCapReached):
            await ledger.reserve(Decimal("0.04"))
    assert len(telegram.attempts) == 2
    assert len(cap_messages(telegram)) == 1


async def test_seventy_percent_alert_once_a_month(session_factory, cap):
    telegram = Telegram()
    ledger = ImageSpendLedger(session_factory=session_factory, notify=telegram, now=Clock())
    await ledger.reserve(Decimal("6.90"))
    assert telegram.attempts == []
    await ledger.reserve(Decimal("0.20"))
    await ledger.reserve(Decimal("0.20"))
    assert [t for t in telegram.delivered if "70%" in t] and len(telegram.delivered) == 1


async def test_a_new_month_and_a_raised_cap_reopen(session_factory, cap):
    cap(0.10)
    clock = Clock()
    ledger = ImageSpendLedger(session_factory=session_factory, notify=Telegram(), now=clock)
    await ledger.reserve(Decimal("0.10"))
    with pytest.raises(ImageCapReached):
        await ledger.reserve(Decimal("0.05"))
    cap(1.0)
    await ledger.reserve(Decimal("0.05"))

    clock.now = datetime(2027, 1, 1, 0, 0, tzinfo=timezone.utc)
    assert await ledger.total() == Decimal("0")
