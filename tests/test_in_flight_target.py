"""Every active channel is checked for its next video on the ten-minute sweep.

History: on 2026-09-11 the owner's rule was "keep 5 in flight per channel, always", and this file
pinned the fill-every-free-slot loop that held it. Spec 0011 (owner, 2026-12-08) replaces that rule:
one video in production per channel, at most 2 a day to review, nothing new while 2 wait for the
owner. On 2026-12-08 the old loop had created five ideas in the same minute, which then queued
8-10 h at asset_gen. The behaviour of the new rule is proven in tests/test_daily_production.py.
What stays pinned here is that the sweep exists: without one, a channel with room sat idle for a
day (measured 2026-09-11).
"""

import inspect

from shared.config import settings
from shared.queue import trigger_idea_gen_if_room


def test_one_video_at_a_time_is_the_production_rule():
    """Spec 0011, requirement 1 - replaces the 2026-09-11 target of 5."""
    assert settings.production_in_flight_limit == 1
    assert settings.daily_review_limit == 2
    assert settings.waiting_review_limit == 2


def test_it_starts_at_most_one_and_reports_it():
    """The caller in self_heal logs this; it is 0 or 1 now, never a batch."""
    assert inspect.signature(trigger_idea_gen_if_room).return_annotation is int
    source = inspect.getsource(trigger_idea_gen_if_room)
    assert "for _ in range(" not in source, "no batch of ideas at once"
    assert "return 0" in source and "return 1" in source


def test_a_held_channel_is_a_no_op():
    """This runs every ten minutes against every channel, so the held case has to stay cheap:
    it returns before queueing anything."""
    source = inspect.getsource(trigger_idea_gen_if_room)
    assert source.index("return 0") < source.index("await enqueue(")


def test_every_active_channel_is_checked_on_the_ten_minute_sweep():
    """The event points only start a video when something finishes; a hold that ends on its own
    (a new UTC day, an upload) is seen by this sweep."""
    from scheduler.main import self_heal_pipeline

    source = inspect.getsource(self_heal_pipeline)

    assert "trigger_idea_gen_if_room" in source
    assert "_active_channels" in source


def test_the_sweep_still_runs_every_ten_minutes():
    """If this cadence is ever slowed, a hold ending on its own waits longer than spec 0011's
    ten minutes."""
    from scheduler.main import WorkerSettings

    heal = [c for c in WorkerSettings.cron_jobs if "self_heal" in str(c.coroutine)]
    assert heal, "self_heal_pipeline must stay scheduled"
    assert len(heal[0].minute) >= 6, "expected a roughly ten-minute cadence"
