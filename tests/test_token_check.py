"""A dead YouTube token should announce itself, not be discovered.

The OAuth consent screen is deliberately left in "Testing" mode
(CLAUDE.md section 6), which expires a refresh token roughly every seven
days, and the owner renews them by hand. Nothing checked them, so the
failure only surfaced when a stage tried to use one - and the stages
that use them are the last in the pipeline, so the gap between a token
dying and anyone noticing was days.

On 2026-09-15 delta_ledger and the Petrichor livestream had both been
dead for a while before it came up. The livestream had been off air.
"""

import inspect

from scheduler.main import WorkerSettings, check_youtube_tokens


def test_it_is_scheduled_daily():
    """Weekly expiry means a daily check catches it within a day; the
    renewal itself is a manual browser step, so the warning has to come
    with time to spare."""
    jobs = [c for c in WorkerSettings.cron_jobs if "check_youtube_tokens" in str(c.coroutine)]

    assert jobs, "the token check must be scheduled"
    assert len(jobs[0].hour) == 1, "once a day is enough for a weekly expiry"


def test_it_actually_exchanges_the_token():
    """A stored expiry date cannot see a revoked token or a changed
    OAuth client. Only a real exchange can."""
    source = inspect.getsource(check_youtube_tokens)

    assert "https://oauth2.googleapis.com/token" in source
    assert '"grant_type": "refresh_token"' in source


def test_it_checks_every_channel_not_just_the_active_ones():
    """A paused channel's token expires too, and unpausing it later with
    a dead token is exactly the surprise this exists to prevent."""
    source = inspect.getsource(check_youtube_tokens)

    assert "_active_channels" not in source
    assert "select(Channel)" in source


def test_one_dead_channel_does_not_hide_the_others():
    """Each channel is checked independently and collected, rather than
    the first failure ending the sweep."""
    source = inspect.getsource(check_youtube_tokens)

    assert "dead.append" in source
    assert "for channel in channels:" in source


def test_a_network_error_is_reported_rather_than_swallowed():
    """A check that silently passes when it could not run is worse than
    no check."""
    source = inspect.getsource(check_youtube_tokens)

    assert "except Exception as exc:" in source
    assert "dead.append((channel.slug, f\"{type(exc).__name__}" in source


def test_it_says_what_to_do_about_it():
    """The fix is the dashboard's renewal page (spec 0026, AC-9); a warning
    that does not point at it costs a round trip every time. The manual
    script it used to name is no longer the way to renew."""
    source = inspect.getsource(check_youtube_tokens)

    assert "/youtube-connections" in source
    assert "get_youtube_token.py" not in source
    assert "notify_telegram" in source
