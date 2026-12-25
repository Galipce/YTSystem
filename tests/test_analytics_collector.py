from datetime import datetime, timedelta, timezone

from services.analytics_collector.generator import _due_windows, _to_float, _to_int


class _FakeVideo:
    def __init__(self, uploaded_at):
        self.uploaded_at = uploaded_at
        self.scheduled_publish_at = self.shorts_scheduled_publish_at = None


def test_due_windows_none_due_right_after_upload():
    video = _FakeVideo(datetime.now(timezone.utc))
    assert _due_windows(video, already_collected=set()) == []


def test_due_windows_48h_due_after_two_days():
    video = _FakeVideo(datetime.now(timezone.utc) - timedelta(hours=49))
    assert _due_windows(video, already_collected=set()) == ["48h"]


def test_due_windows_both_due_after_a_week_and_skips_already_collected():
    video = _FakeVideo(datetime.now(timezone.utc) - timedelta(days=8))
    assert set(_due_windows(video, already_collected=set())) == {"48h", "7d"}
    assert _due_windows(video, already_collected={"48h"}) == ["7d"]
    assert _due_windows(video, already_collected={"48h", "7d"}) == []


def test_to_int_and_to_float_pass_through_none():
    assert _to_int(None) is None
    assert _to_float(None) is None
    assert _to_int("42") == 42
    assert _to_float("3.5") == 3.5
