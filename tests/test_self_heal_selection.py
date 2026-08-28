"""self_heal has to look at the STALEST rows, not the oldest-created one.

Found live 2026-08-28: an ElevenLabs outage killed the asset_gen jobs for
eight videos. Seven of them then sat in ORIGINALITY_PASSED for 138-556
minutes against a 100-minute threshold while self_heal ran every 10
minutes and never re-triggered anything - because it examined exactly one
row, chosen by `created_at`, and that row happened to be the newest-
updated of the group (80 minutes, not yet stale). One fresh video at the
head of the queue hid the entire backlog behind it.
"""

import pathlib
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import pytest

# Read from source rather than importing scheduler.main, which pulls in arq
# (a container-only dependency, not installed for the local test run).
_SCHEDULER = pathlib.Path(__file__).resolve().parents[1] / "scheduler" / "main.py"
_SRC = _SCHEDULER.read_text(encoding="utf-8")
STALE_SWEEP_CAP = int(re.search(r"^STALE_SWEEP_CAP = (\d+)", _SRC, re.M).group(1))


def test_self_heal_orders_by_updated_at_not_created_at():
    """The fix itself, asserted against the real source: ordering by
    created_at is what hid the backlog."""
    assert "order_by(Video.updated_at.asc())" in _SRC
    assert "order_by(Video.created_at.asc())" not in _SRC.split("STALE_CHECKS = [")[1]

NOW = datetime(2026, 8, 28, 21, 11, tzinfo=timezone.utc)
STALE_MINUTES = 100


@dataclass
class Row:
    """Shape of the row self_heal selects: (id, updated_at, count, state)."""

    id: str
    created_at: datetime
    updated_at: datetime


# The real situation, reconstructed: the video created first is the one
# most recently updated, because its job failed and retried last.
BACKLOG = [
    Row("procrastination", NOW - timedelta(hours=9), NOW - timedelta(minutes=80)),
    Row("loneliness", NOW - timedelta(hours=8), NOW - timedelta(minutes=556)),
    Row("meta-payout", NOW - timedelta(hours=7), NOW - timedelta(minutes=378)),
    Row("school-fail", NOW - timedelta(hours=6), NOW - timedelta(minutes=139)),
    Row("perfectionism", NOW - timedelta(hours=5), NOW - timedelta(minutes=138)),
]


def _select(rows, order_by, limit):
    return sorted(rows, key=lambda r: getattr(r, order_by))[:limit]


def _stale(rows):
    cutoff = NOW - timedelta(minutes=STALE_MINUTES)
    return [r for r in rows if r.updated_at < cutoff]


def test_the_old_selection_healed_nothing():
    """Guards the regression itself: ordering by created_at with limit=1
    finds no stale row here, even though four are badly overdue."""
    picked = _select(BACKLOG, "created_at", 1)
    assert [r.id for r in picked] == ["procrastination"]
    assert _stale(picked) == [], "the one row examined was not stale - backlog invisible"


def test_ordering_by_updated_at_surfaces_the_backlog():
    """The backlog becomes visible, stalest first. The cap bounds how many
    are swept per tick, so the rest are picked up on later ticks - what
    matters is that they are no longer invisible."""
    picked = _select(BACKLOG, "updated_at", STALE_SWEEP_CAP)
    stale = _stale(picked)
    assert stale, "the backlog must be visible at all"
    assert stale[0].id == "loneliness", "stalest video must be handled first"
    assert [r.id for r in stale] == ["loneliness", "meta-payout", "school-fail"][: len(stale)]


def test_repeated_ticks_eventually_drain_the_backlog():
    """No video is starved: once the stalest are re-triggered (and their
    updated_at moves), the next tick reaches the ones behind them."""
    remaining = list(BACKLOG)
    healed = []
    for _ in range(5):
        stale = _stale(_select(remaining, "updated_at", STALE_SWEEP_CAP))
        if not stale:
            break
        healed += [r.id for r in stale]
        remaining = [r for r in remaining if r not in stale]
    assert set(healed) == {"loneliness", "meta-payout", "school-fail", "perfectionism"}
    assert [r.id for r in remaining] == ["procrastination"], "only the fresh one is left"


def test_the_not_yet_stale_video_is_left_alone():
    stale = _stale(_select(BACKLOG, "updated_at", STALE_SWEEP_CAP))
    assert "procrastination" not in [r.id for r in stale]


def test_sweep_is_capped():
    """A large backlog must not enqueue unboundedly - the box is shared."""
    many = [
        Row(f"v{i}", NOW - timedelta(hours=i), NOW - timedelta(minutes=200 + i))
        for i in range(50)
    ]
    picked = _select(many, "updated_at", STALE_SWEEP_CAP)
    assert len(_stale(picked)) == STALE_SWEEP_CAP


@pytest.mark.parametrize("minutes,expected", [(99, False), (100, False), (101, True)])
def test_threshold_boundary(minutes, expected):
    row = Row("x", NOW, NOW - timedelta(minutes=minutes))
    assert bool(_stale([row])) is expected
