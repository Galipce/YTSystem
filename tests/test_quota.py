"""The quota day boundary is the whole point of this module, and it is
not observable from any other test - a wrong boundary doesn't raise, it
just silently lets calls through that YouTube then rejects with a real
403 (found in production 2026-08-26). These pin it down directly."""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from shared.quota import YouTubeQuotaTracker


def _key_at(monkeypatch, iso_utc: str) -> str:
    """Freezes shared.quota's clock at one real UTC instant and returns
    the redis key the tracker would use for it."""

    class _FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.fromisoformat(iso_utc).astimezone(tz) if tz else datetime.fromisoformat(iso_utc)

    monkeypatch.setattr("shared.quota.datetime", _FrozenDatetime)
    tracker = YouTubeQuotaTracker(redis=object(), channel_id="c1", daily_quota_units=10000)
    return tracker._today_key()


def test_quota_day_rolls_at_pacific_midnight_not_utc(monkeypatch):
    """The 7-8h window between 00:00 UTC and midnight PT is the actual
    bug: YouTube is still counting the previous quota day there, so the
    key must NOT have rolled over yet."""
    assert _key_at(monkeypatch, "2026-08-26T21:28:00+00:00").endswith("2026-08-26")  # 14:28 PDT, same day
    assert _key_at(monkeypatch, "2026-08-27T02:00:00+00:00").endswith("2026-08-26")  # 19:00 PDT, STILL day 26
    assert _key_at(monkeypatch, "2026-08-27T08:00:00+00:00").endswith("2026-08-27")  # 01:00 PDT, now day 27


def test_quota_day_boundary_survives_dst_transition(monkeypatch):
    """America/Los_Angeles, not a fixed offset - PST is UTC-8, PDT is
    UTC-7, so a hardcoded offset would be an hour wrong for half the
    year and shift the rollover into the wrong day at the edges."""
    # 2026-11-01 is the PDT->PST transition (09:00 UTC). Either side of it
    # the quota day must still be Nov 1 - a fixed -8 (PST) offset applied
    # while PDT is really in effect would push 07:30 UTC back to Oct 31.
    assert _key_at(monkeypatch, "2026-11-01T07:30:00+00:00").endswith("2026-11-01")  # 00:30 PDT
    assert _key_at(monkeypatch, "2026-11-01T09:30:00+00:00").endswith("2026-11-01")  # 01:30 PST, after the fallback
    # 06:30 UTC is 23:30 PDT on Oct 31 - genuinely still the prior quota day.
    assert _key_at(monkeypatch, "2026-11-01T06:30:00+00:00").endswith("2026-10-31")


def test_pacific_zone_is_used_at_all():
    """Guards against a silent revert to `datetime.now(timezone.utc)` -
    the shape the original bug had."""
    from shared.quota import _QUOTA_TIMEZONE

    assert _QUOTA_TIMEZONE == ZoneInfo("America/Los_Angeles")
    assert _QUOTA_TIMEZONE != timezone.utc
