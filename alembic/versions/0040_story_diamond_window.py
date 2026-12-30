"""Restart of the measurement window for the Story Diamond format (spec 0028)

Revision ID: 0040
Revises: 0039
Create Date: 2026-12-24

Runs at deploy, so it records the deploy day (Europe/Istanbul); the window starts on the first
Monday after it. When a restart on that Monday is already recorded (a fresh database runs 0039 the
same day), its row keeps its reason and gains this one. No schema change.
"""
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Sequence, Union
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from alembic import op

revision: str = "0040"
down_revision: Union[str, None] = "0039"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

REASON = (
    "specs 0027 and 0028 changed the format (Delta Ledger scripts from 8 minutes, the Story Diamond "
    "on both channels); the owner restarted the window on 2026-12-24"
)
_JOIN = " | "

_windows = sa.table(
    "measurement_windows",
    sa.column("id", sa.Uuid()),
    sa.column("start", sa.Date()),
    sa.column("reason", sa.Text()),
    sa.column("recorded_on", sa.Date()),
)


def _restart_start(deploy_day: date) -> date:
    # the first Monday strictly after the deploy day - same rule as shared.measurement.restart_start
    return deploy_day + timedelta(days=7 - deploy_day.weekday())


def apply(connection, deploy_day: date) -> None:
    start = _restart_start(deploy_day)
    earlier = connection.execute(sa.select(_windows.c.reason).where(_windows.c.start == start)).scalar_one_or_none()
    if earlier is None:
        connection.execute(_windows.insert().values(id=uuid.uuid4(), start=start, reason=REASON,
                                                    recorded_on=deploy_day))
    else:
        connection.execute(_windows.update().where(_windows.c.start == start)
                           .values(reason=earlier + _JOIN + REASON))


def revert(connection) -> None:
    """Removes only what apply() added: its own row, or its part of another restart's reason."""
    connection.execute(_windows.delete().where(_windows.c.reason == REASON))
    for start, reason in connection.execute(sa.select(_windows.c.start, _windows.c.reason)).all():
        if reason.endswith(_JOIN + REASON):
            connection.execute(_windows.update().where(_windows.c.start == start)
                               .values(reason=reason[: -len(_JOIN + REASON)]))


def upgrade() -> None:
    apply(op.get_bind(), datetime.now(timezone.utc).astimezone(ZoneInfo("Europe/Istanbul")).date())


def downgrade() -> None:
    revert(op.get_bind())
