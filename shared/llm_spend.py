"""Monthly Anthropic spend ledger for the Claude text path (spec 0002, ADR 0022).

Our own estimate from each response's token usage; Anthropic's prepaid
balance stays the physical limit. Every number is rounded UP so the total
never under-states what was billed.

Concurrency: several worker processes write here. Each write is one
single-row statement (UPDATE ... RETURNING, or INSERT), so no Python lock is
needed. An alert is "claimed" by setting its column where it is still NULL -
only the worker whose UPDATE returns the row sends the message, and it puts
the column back to NULL when Telegram does not take it, so the next request
tries again.
"""

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from decimal import ROUND_CEILING, Decimal

from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError

from shared.config import settings
from shared.models import LlmSpendMonth

logger = logging.getLogger(__name__)

ALERT_RATIO = Decimal("0.7")
LONG_PROMPT_TOKENS = 100_000
_MTOK = Decimal(1_000_000)
_CENT_FRACTION = Decimal("0.000001")

# USD per million tokens: (prompt <= 100K tokens), (prompt > 100K tokens),
# each as (input, output). Claude Haiku 5.5 list prices, checked 2026-12-06.
# Thinking tokens are billed as output and are already in output_tokens.
PRICES_PER_MTOK: dict[str, tuple[tuple[Decimal, Decimal], tuple[Decimal, Decimal]]] = {
    "claude-haiku-5-5": (
        (Decimal("0.10"), Decimal("0.50")),
        (Decimal("0.50"), Decimal("2.50")),
    ),
}


class SpendCapReached(RuntimeError):
    """The month's Anthropic spend has reached ANTHROPIC_MONTHLY_CAP_USD."""


class UnpricedModel(ValueError):
    """A model with no entry in PRICES_PER_MTOK - its spend could not be capped."""


def require_priced(model: str) -> None:
    if model not in PRICES_PER_MTOK:
        raise UnpricedModel(
            f"CLAUDE_TEXT_MODEL={model!r} has no price in shared/llm_spend.py - "
            "add its prices before using it, or the monthly cap cannot hold"
        )


def cost_usd(model: str, usage) -> Decimal:
    """Cost of one answered request. Cached prompt tokens are counted at the
    full input price (spec 0002, requirement 3)."""
    require_priced(model)
    prompt_tokens = sum(
        int(getattr(usage, name, 0) or 0)
        for name in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
    )
    output_tokens = int(getattr(usage, "output_tokens", 0) or 0)
    short, long = PRICES_PER_MTOK[model]
    price_in, price_out = long if prompt_tokens > LONG_PROMPT_TOKENS else short
    cost = (prompt_tokens * price_in + output_tokens * price_out) / _MTOK
    return cost.quantize(_CENT_FRACTION, rounding=ROUND_CEILING).normalize()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _default_session_factory():
    from shared.db import get_session

    return get_session()


async def _default_notify(text: str) -> bool:
    from shared.notify import notify_telegram

    return await notify_telegram(text)


def _usd(value) -> str:
    return f"${Decimal(value):.2f}"


class SpendLedger:
    def __init__(
        self,
        session_factory: Callable | None = None,
        notify: Callable[[str], Awaitable[bool]] | None = None,
        now: Callable[[], datetime] | None = None,
    ):
        self._session_factory = session_factory or _default_session_factory
        self._notify = notify or _default_notify
        self._now = now or _utc_now

    def _month(self) -> str:
        return self._now().astimezone(timezone.utc).strftime("%Y-%m")

    @staticmethod
    def _cap() -> Decimal:
        # Read on every call: raising the setting takes effect without a code change.
        return Decimal(str(settings.anthropic_monthly_cap_usd))

    async def total(self) -> Decimal:
        async with self._session_factory() as session:
            value = await session.scalar(
                select(LlmSpendMonth.total_usd).where(LlmSpendMonth.month == self._month())
            )
        return Decimal(str(value)) if value is not None else Decimal("0")

    async def ensure_open(self) -> None:
        """Refuse before anything is sent once the month's total is at the cap."""
        month, cap = self._month(), self._cap()
        total = await self.total()
        if total >= cap:
            await self._alert_once("cap", month, total, cap)
            raise SpendCapReached(
                f"Anthropic monthly spend cap {_usd(cap)} reached for {month} "
                f"(spent {_usd(total)}); text generation is refused until next month "
                "or a higher ANTHROPIC_MONTHLY_CAP_USD"
            )

    async def add(self, cost: Decimal) -> Decimal:
        """Add one request's cost; returns the month's new total and sends any
        alert this crossing earned."""
        month, cap = self._month(), self._cap()
        total = await self._add(month, cost)
        if total >= cap * ALERT_RATIO:
            await self._alert_once("70", month, total, cap)
        if total >= cap:
            await self._alert_once("cap", month, total, cap)
        return total

    async def _add(self, month: str, cost: Decimal) -> Decimal:
        stmt = (
            update(LlmSpendMonth)
            .where(LlmSpendMonth.month == month)
            .values(total_usd=LlmSpendMonth.total_usd + cost)
            .returning(LlmSpendMonth.total_usd)
        )
        async with self._session_factory() as session:
            row = (await session.execute(stmt)).first()
            if row is None:
                try:
                    await session.execute(insert(LlmSpendMonth).values(month=month, total_usd=cost))
                    await session.commit()
                    return Decimal(str(cost))
                except IntegrityError:  # another worker opened the month first
                    await session.rollback()
                    row = (await session.execute(stmt)).first()
            await session.commit()
        return Decimal(str(row[0]))

    async def _alert_once(self, kind: str, month: str, total: Decimal, cap: Decimal) -> None:
        column = LlmSpendMonth.alert_70_sent_at if kind == "70" else LlmSpendMonth.alert_cap_sent_at
        threshold = cap * ALERT_RATIO if kind == "70" else cap
        claim = (
            update(LlmSpendMonth)
            .where(
                LlmSpendMonth.month == month,
                column.is_(None),
                LlmSpendMonth.total_usd >= threshold,
            )
            .values({column: self._now()})
            .returning(LlmSpendMonth.month)
        )
        async with self._session_factory() as session:
            claimed = (await session.execute(claim)).first() is not None
            await session.commit()
        if not claimed:
            return

        if kind == "70":
            text = (
                f"YTSystem: Anthropic spend for {month} is {_usd(total)} - 70% of the "
                f"{_usd(cap)} monthly cap."
            )
        else:
            text = (
                f"YTSystem: Anthropic monthly cap reached - {_usd(total)} of {_usd(cap)} for "
                f"{month}. Text generation is paused until next month or a higher "
                "ANTHROPIC_MONTHLY_CAP_USD."
            )
        delivered = False
        try:
            delivered = await self._notify(text)
        except Exception as exc:  # an alert must never break generation
            logger.error("llm_spend: %s alert failed: %s", kind, exc)
        finally:
            # Also on cancellation (job timeout, shutdown mid-send): an alert
            # counts as sent only once delivered (review round 1, L-3).
            if not delivered:
                release = update(LlmSpendMonth).where(LlmSpendMonth.month == month).values({column: None})
                async with self._session_factory() as session:
                    await session.execute(release)
                    await session.commit()
