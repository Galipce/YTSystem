"""Pausing a channel has to mean it spends no capacity anywhere.

It used to stop only new ideas: idea_gen reads Channel.status, but every
other stage claims by video state alone. So a paused channel's existing
videos kept taking the render and quality-gate slots - both single-job
stages - from the channel actually being worked on.

Found live 2026-09-07: two Mind Patterns videos created on 5 and 8 August
were holding those slots while Delta Ledger, the channel the pause was
meant to clear the way for, queued behind them.
"""

import inspect

from shared.db import claim_oldest_video


def _source() -> str:
    return inspect.getsource(claim_oldest_video)


def test_the_claim_query_joins_the_channel():
    source = _source()

    assert "join(Channel, Channel.id == Video.channel_id)" in source


def test_only_active_channels_are_claimable():
    source = _source()

    assert 'where(Channel.status == "active")' in source


def test_the_callers_conditions_are_still_applied():
    """The status filter is added to the stage's own conditions, not
    instead of them."""
    source = _source()

    assert "where(*conditions" in source


def test_channel_fairness_is_unchanged():
    """The per-channel ranking is what stops a deep backlog starving a
    quieter channel; filtering paused channels must not disturb it."""
    source = _source()

    assert "partition_by=Video.channel_id" in source
    assert "channel_rank.asc()" in source


def test_the_grace_window_still_applies():
    source = _source()

    assert "Video.claimed_at < claim_cutoff" in source
