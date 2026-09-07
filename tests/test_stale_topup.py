"""self_heal's stale re-trigger used to ignore its own queue.

A stale re-trigger is a bare "wake up and claim the oldest eligible
video" job - no arguments, so any one of them does exactly what all of
them would. The sweep enqueued one per stale video every 10 minutes
regardless of how many identical jobs were already waiting.

Measured live 2026-09-07: 11 videos stuck in ASSETS_READY produced
roughly 1,580 jobs a day against an assembler that consumes about 24.
The queue stood at 273 and jobs were starting 24 hours after being
enqueued. Nothing was blocked - each job still claims the newest
eligible work when it finally runs - but a 24-hour-deep queue hides a
genuine stall completely, and that is the failure this prevents.
"""

from scheduler.main import STALE_ENQUEUE_CEILING, _top_up_count


def test_an_empty_queue_gets_the_backlog_up_to_the_ceiling():
    assert _top_up_count(stale=11, pending=0) == STALE_ENQUEUE_CEILING


def test_a_small_backlog_is_not_padded_to_the_ceiling():
    """Two stuck videos need two wake-ups, not four."""
    assert _top_up_count(stale=2, pending=0) == 2


def test_a_queue_that_already_has_enough_gets_nothing():
    """The bug: this returned 11 every ten minutes, forever."""
    assert _top_up_count(stale=11, pending=STALE_ENQUEUE_CEILING) == 0


def test_an_over_deep_queue_never_asks_for_a_negative_number():
    """The 273-deep queue this was found on - range() of a negative
    number is silently empty, but the intent must be explicit."""
    assert _top_up_count(stale=11, pending=273) == 0


def test_a_partially_drained_queue_is_topped_back_up():
    assert _top_up_count(stale=11, pending=1) == STALE_ENQUEUE_CEILING - 1


def test_nothing_stale_asks_for_nothing():
    assert _top_up_count(stale=0, pending=0) == 0
