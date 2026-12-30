"""Spec 0024 (Requirement 7, AC-9) - the share still watching at 30 seconds on the weekly
scorecard: the retention point at 30 s or the nearest one before it, "no data yet" without
data, and a channel median that ignores such videos. Real SQL on aiosqlite; YouTube is a fake."""

from datetime import date, datetime, timezone

from shared import scorecard as sc
from tests.test_scorecard import WEEK2, FakeClient, env  # noqa: F401  (fixture)


def _curve(step_value):
    """A YouTube-style curve: a point every 1% of the length."""
    return [(round(i / 100, 2), step_value(i)) for i in range(1, 101)]


def test_a_584_second_video_reads_the_point_before_30_seconds():
    curve = _curve(lambda i: 1.0 - i / 100)  # 0.05 -> 0.95, 0.06 -> 0.94
    # 30 / 584 = 0.0514: the 0.05 point (29.2 s) is the nearest at or before 30 s
    assert sc.retention_at(curve, 584) == 95.0


def test_a_200_second_video_reads_the_point_at_30_seconds():
    curve = _curve(lambda i: 0.5 if i == 15 else 0.1)
    assert sc.retention_at(curve, 200) == 50.0  # 30 / 200 = 0.15 exactly


def test_no_data_is_never_a_number():
    assert sc.retention_at([], 584) is None
    assert sc.retention_at(None, 584) is None
    assert sc.retention_at(_curve(lambda i: 0.5), None) is None
    assert sc.retention_at(_curve(lambda i: 0.5), 3600) is None  # 30 s is before the first (1%) point


async def test_the_card_shows_each_long_form_video_and_the_median(env):
    ch = await env.channel()
    await env.long(ch, "A", date(2026, 12, 15), shorts_id="SA")
    await env.long(ch, "B", date(2026, 12, 17))
    await env.long(ch, "C", date(2026, 12, 19))  # no data yet
    env.client.durations = {"A": 584, "B": 200, "C": 300}
    env.client.curves = {"A": _curve(lambda i: 0.41 if i == 5 else 0.2),
                         "B": _curve(lambda i: 0.6 if i == 15 else 0.2)}
    assert await env.run(WEEK2) == "sent"
    (send,) = await env.sends()
    card = send.payload["cards"][0]
    assert [(r["id"], r["pct"]) for r in card["retention"]] == [("A", 41.0), ("B", 60.0), ("C", None)]
    assert card["retention_median"] == 50.5  # C is ignored, not counted as zero
    text = env.sent[0]
    assert "Still watching at 30 s - title A: 41.0%" in text
    assert "Still watching at 30 s - title C: no data yet" in text
    assert "Still watching at 30 s - channel median: 50.5%" in text
    assert "SA" not in [r["id"] for r in card["retention"]]  # long-form only


async def test_a_channel_without_any_data_shows_no_data_yet(env):
    ch = await env.channel()
    await env.long(ch, "A", date(2026, 12, 15))
    env.client.curves = {"A": RuntimeError("analytics down")}
    assert await env.run(WEEK2) == "sent"
    card = (await env.sends())[0].payload["cards"][0]
    assert card["retention"][0]["error"] is True and card["retention_median"] is None
    assert "Still watching at 30 s - title A: unavailable" in env.sent[0]
    assert "Still watching at 30 s - channel median: no data yet" in env.sent[0]


async def test_a_video_published_after_the_analytics_day_is_not_asked_for(env):
    ch = await env.channel()
    await env.long(ch, "NEW", date(2026, 12, 27))  # Analytics runs 2 days behind 2026-12-28
    calls = []
    original = env.client.get_retention_curve

    async def counting(video_id, start, end):
        calls.append(video_id)
        return await original(video_id, start, end)

    env.client.get_retention_curve = counting
    assert await env.run(WEEK2) == "sent"
    assert calls == [] and (await env.sends())[0].payload["cards"][0]["retention"][0]["pct"] is None


async def test_the_retention_curve_call_is_read_only():
    from shared.youtube_client import YouTubeClient

    client = object.__new__(YouTubeClient)
    seen = []

    async def fake_analytics(params):
        seen.append(params)
        return {"columnHeaders": [{"name": "elapsedVideoTimeRatio"}, {"name": "audienceWatchRatio"}],
                "rows": [[0.02, 0.8], [0.01, 0.9]]}

    client._analytics_get = fake_analytics
    assert await client.get_retention_curve("v1", "2026-12-14", "2026-12-26") == [(0.01, 0.9), (0.02, 0.8)]
    assert seen[0]["filters"] == "video==v1" and seen[0]["dimensions"] == "elapsedVideoTimeRatio"
    assert seen[0]["metrics"] == "audienceWatchRatio"
