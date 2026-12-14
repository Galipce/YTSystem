"""Monthly image-model spend ledger (spec 0023, requirement 6-7; ADR 0024).

Same shape as shared/llm_spend.py: one row per UTC month, written only with single-row
statements, so several workers share it without a Python lock. Every amount is the list price
rounded UP (shared/image_client.py adds a prompt allowance).

The cap is hard: an image's price is *reserved* with one conditional UPDATE
(`total + price <= cap`) before the request is sent and given back if no image arrives, so two
workers can never both slip past the last dollar. A refused reservation raises
`ImageCapReached` - the caller makes a fallback variant and production continues.

Alerts (Telegram): 70 % of the cap once a month; "cap reached" once per UTC day while the cap
holds (spec 0023, requirement 7). An alert is claimed by an UPDATE that only one worker wins,
and released again when Telegram does not take it, so the next request tries again.
"""

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from decimal import ROUND_CEILING, Decimal

from sqlalchemy import insert, or_, select, update
from sqlalchemy.exc import IntegrityError

from shared.config import settings
from shared.image_client import ImageCapReached
from shared.models import ImageSpendMonth

logger = logging.getLogger(__name__)

ALERT_RATIO = Decimal("0.7")
_FRACTION = Decimal("0.000001")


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


def _round_up(value: Decimal) -> Decimal:
    return Decimal(value).quantize(_FRACTION, rounding=ROUND_CEILING)


class ImageSpendLedger:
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

    def current_month(self) -> str:
        """The month a reservation made now is booked to; the caller hands it to `reserve` and
        `refund` so a refund after midnight UTC gives back to the month it was taken from."""
        return self._month()

    def _day(self) -> str:
        return self._now().astimezone(timezone.utc).strftime("%Y-%m-%d")

    @staticmethod
    def cap() -> Decimal:
        # Read on every call: raising the setting takes effect without a code change.
        return Decimal(str(settings.image_monthly_cap_usd))

    async def total(self) -> Decimal:
        async with self._session_factory() as session:
            value = await session.scalar(
                select(ImageSpendMonth.total_usd).where(ImageSpendMonth.month == self._month())
            )
        return Decimal(str(value)) if value is not None else Decimal("0")

    async def reserve(self, price: Decimal, month: str | None = None) -> Decimal:
        """Book `price` against `month` (default: this month), or raise ImageCapReached when it
        would pass the cap. Returns the month's new total."""
        month, cap, price = month or self._month(), self.cap(), _round_up(price)
        total = await self._reserve(month, price, cap)
        if total is None:
            spent = await self.total()
            await self._alert_cap(month, spent, cap)
            raise ImageCapReached(
                f"image monthly cap {_usd(cap)} reached for {month} (spent {_usd(spent)}); "
                "thumbnails use fallback compositions until next month or a higher "
                "IMAGE_MONTHLY_CAP_USD"
            )
        if total >= cap * ALERT_RATIO:
            await self._alert_70(month, total, cap)
        return total

    async def refund(self, price: Decimal, month: str | None = None) -> None:
        """Give back a reservation whose request brought no image, to the month it was booked to
        (review r1, Info-3a: a refund after midnight UTC must not lower the new month)."""
        stmt = (
            update(ImageSpendMonth)
            .where(ImageSpendMonth.month == (month or self._month()))
            .values(total_usd=ImageSpendMonth.total_usd - _round_up(price))
        )
        async with self._session_factory() as session:
            await session.execute(stmt)
            await session.commit()

    async def _reserve(self, month: str, price: Decimal, cap: Decimal) -> Decimal | None:
        if price > cap:
            return None
        stmt = (
            update(ImageSpendMonth)
            .where(ImageSpendMonth.month == month, ImageSpendMonth.total_usd + price <= cap)
            .values(total_usd=ImageSpendMonth.total_usd + price)
            .returning(ImageSpendMonth.total_usd)
        )
        async with self._session_factory() as session:
            row = (await session.execute(stmt)).first()
            if row is None:
                exists = await session.scalar(
                    select(ImageSpendMonth.month).where(ImageSpendMonth.month == month)
                )
                if exists is not None:  # the month is open and this image would pass the cap
                    await session.commit()
                    return None
                try:
                    await session.execute(insert(ImageSpendMonth).values(month=month, total_usd=price))
                    await session.commit()
                    return price
                except IntegrityError:  # another worker opened the month first
                    await session.rollback()
                    row = (await session.execute(stmt)).first()
                    await session.commit()
                    return Decimal(str(row[0])) if row is not None else None
            await session.commit()
        return Decimal(str(row[0]))

    async def _alert_70(self, month: str, total: Decimal, cap: Decimal) -> None:
        column = ImageSpendMonth.alert_70_sent_at
        claim = (
            update(ImageSpendMonth)
            .where(
                ImageSpendMonth.month == month,
                column.is_(None),
                ImageSpendMonth.total_usd >= cap * ALERT_RATIO,
            )
            .values({column: self._now()})
            .returning(ImageSpendMonth.month)
        )
        text = (
            f"YTSystem: image-model spend for {month} is {_usd(total)} - 70% of the "
            f"{_usd(cap)} monthly cap."
        )
        await self._send_claimed(claim, text, release={column: None}, month=month)

    async def _alert_cap(self, month: str, total: Decimal, cap: Decimal) -> None:
        day = self._day()
        column = ImageSpendMonth.cap_alert_day
        claim = (
            update(ImageSpendMonth)
            .where(ImageSpendMonth.month == month, or_(column.is_(None), column != day))
            .values({column: day})
            .returning(ImageSpendMonth.month)
        )
        text = (
            f"YTSystem: image-model monthly cap reached - {_usd(total)} of {_usd(cap)} for "
            f"{month}. Thumbnails are made as fallback compositions (no generated image) until "
            "next month or a higher IMAGE_MONTHLY_CAP_USD. Production continues."
        )
        await self._send_claimed(claim, text, release={column: None}, month=month)

    async def _send_claimed(self, claim, text: str, release: dict, month: str) -> None:
        async with self._session_factory() as session:
            claimed = (await session.execute(claim)).first() is not None
            await session.commit()
        if not claimed:
            return
        delivered = False
        try:
            delivered = await self._notify(text)
        except Exception as exc:  # an alert must never break production
            logger.error("image_spend: alert failed: %s", exc)
        finally:
            if not delivered:
                stmt = update(ImageSpendMonth).where(ImageSpendMonth.month == month).values(release)
                async with self._session_factory() as session:
                    await session.execute(stmt)
                    await session.commit()
