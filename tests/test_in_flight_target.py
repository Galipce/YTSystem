"""Every active channel is held at its in-flight target.

Adding one idea per call only holds a cap when exactly one slot frees at
a time, which is not what happens here: a channel gets unpaused with a
backlog, several videos finish together, or a bulk re-processing pass
moves a batch at once.

Measured 2026-09-11 with both channels live: delta_ledger sat at 1 video
in production and mind_patterns produced no new idea for a full day,
while both had room. The 6h cron and the two event points (a video
reaching PENDING_REVIEW, a video being rejected) only ever refill a slot
when something finishes - nothing was watching for a channel that was
simply below target.

Explicit user instruction that day: keep 5 in flight per channel,
always.
"""

import inspect

from shared import queue as queue_module
from shared.queue import trigger_idea_gen_if_room


def test_it_fills_every_free_slot_not_just_one():
    source = inspect.getsource(trigger_idea_gen_if_room)

    assert "room = max_in_flight - (count or 0)" in source
    assert "for _ in range(room):" in source, "one enqueue per free slot"


def test_it_reports_how_many_it_queued():
    """The caller in self_heal logs this; a bool cannot say 'three'."""
    assert inspect.signature(trigger_idea_gen_if_room).return_annotation is int

    source = inspect.getsource(trigger_idea_gen_if_room)
    assert "return room" in source
    assert "return 0" in source, "a full channel queues nothing"


def test_a_full_channel_is_a_no_op():
    """This now runs every ten minutes against every channel, so the
    full case has to stay cheap and silent."""
    source = inspect.getsource(trigger_idea_gen_if_room)
    body = source[source.index("room = max_in_flight"):]

    assert body.index("return 0") < body.index("enqueue"), "returns before queueing anything"


def test_the_target_is_held_on_the_ten_minute_sweep():
    """The 6h cron and the two event points only refill when something
    finishes. A channel merely below target was invisible to all three."""
    from scheduler.main import self_heal_pipeline

    source = inspect.getsource(self_heal_pipeline)

    assert "trigger_idea_gen_if_room" in source
    assert "_active_channels" in source


def test_the_sweep_still_runs_every_ten_minutes():
    """If this cadence is ever slowed, the in-flight target goes with
    it."""
    from scheduler.main import WorkerSettings

    heal = [c for c in WorkerSettings.cron_jobs if "self_heal" in str(c.coroutine)]
    assert heal, "self_heal_pipeline must stay scheduled"
    assert len(heal[0].minute) >= 6, "expected a roughly ten-minute cadence"
