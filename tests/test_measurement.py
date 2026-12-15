"""Spec 0021 - the fixed window, thresholds and decision rule (AC-1, AC-5)."""

from datetime import date, timedelta

import pytest

from shared import measurement as m


def test_window_constants_match_spec():
    # AC-1: the values the spec fixed before the window - a change here is a spec change.
    assert m.WINDOW_START == date(2026, 12, 14) and m.WINDOW_START.weekday() == 0
    assert m.WINDOW_END == date(2027, 2, 7) and m.WINDOW_END.weekday() == 6
    assert m.REPORT_DAY == date(2027, 2, 8)
    assert (m.MIN_IMPRESSIONS, m.MIN_CTR, m.MIN_VIEWED_PCT, m.MIN_BROWSE_SUGGESTED_SHARE) == (300, 3.0, 30.0, 15.0)
    assert (m.STOP_BELOW, m.MIN_JUDGED, m.JUDGED_WEEKS, m.BASELINE_IMPRESSIONS) == (62, 10, 6, 31)
    assert m.DECIDING_CHANNEL == "mind_patterns"


def _metrics(impressions=400, ctr=4.0, viewed=35.0, share=20.0, count=12):
    return m.Metrics(impressions=impressions, ctr=ctr, viewed_pct=viewed, browse_suggested=share, count=count)


@pytest.mark.parametrize(
    "metrics, decision",
    [
        (_metrics(), m.CONTINUE),  # all four met
        (_metrics(impressions=300, ctr=3.0, viewed=30.0, share=15.0), m.CONTINUE),  # exactly on every line
        (_metrics(impressions=300, ctr=2.9), m.CHANGE),
        (_metrics(viewed=29.9), m.CHANGE),
        (_metrics(share=14.9), m.CHANGE),
        (_metrics(share=None), m.WAITING),  # no traffic data: neither a pass nor a change (review r1, H-2)
        (_metrics(ctr=None), m.WAITING),
        (_metrics(ctr=2.0, share=None), m.CHANGE),  # a known miss settles it (review r2, Low-1)
        (_metrics(viewed=None, share=14.0), m.CHANGE),
        (_metrics(impressions=299, share=None), m.CHANGE),  # impressions alone settle it
        (_metrics(impressions=61, ctr=None), m.STOP),
        (_metrics(impressions=299), m.CHANGE),
        (_metrics(impressions=62), m.CHANGE),
        (_metrics(impressions=61), m.STOP),
        (_metrics(count=9), m.NOT_ENOUGH),
        (_metrics(count=10), m.CONTINUE),
        (_metrics(impressions=None), m.WAITING),
    ],
)
def test_decision_boundaries(metrics, decision):
    assert m.decide(metrics) == decision


def test_weeks():
    assert m.week_of(date(2026, 12, 13)) == 0
    assert m.week_of(date(2026, 12, 14)) == 1
    assert m.week_of(date(2026, 12, 20)) == 1
    assert m.week_of(date(2026, 12, 21)) == 2
    assert m.week_of(date(2027, 2, 7)) == 8
    assert m.week_of(date(2027, 2, 8)) == 9
    assert m.completed_weeks(date(2026, 12, 14)) == 0
    assert m.completed_weeks(date(2026, 12, 21)) == 1
    assert m.completed_weeks(date(2026, 12, 23)) == 1
    assert m.completed_weeks(date(2027, 2, 8)) == 8
    assert m.completed_weeks(date(2027, 5, 1)) == 8
    assert m.in_judged_weeks(date(2027, 1, 24)) and not m.in_judged_weeks(date(2027, 1, 25))
    assert not m.in_judged_weeks(date(2026, 12, 13))


def test_statuses_and_median():
    assert m.median([5, None, 1, 3]) == 3.0
    assert m.median([]) is None
    s = m.statuses(_metrics(ctr=None))
    assert s["ctr"] == m.NO_DATA and s["impressions"] == m.MET
    assert all(v == m.NO_DATA for v in m.statuses(_metrics(count=0)).values())


# --- Spec 0024 (Requirement 1): the window restarts on the first Monday after the deploy ------


@pytest.mark.parametrize(
    "deploy_day, start",
    [
        (date(2026, 12, 21), date(2026, 12, 28)),  # a Monday deploy: 00:00 is past, so the next Monday
        (date(2026, 12, 16), date(2026, 12, 21)),  # a Wednesday deploy
        (date(2026, 12, 20), date(2026, 12, 21)),  # a Sunday deploy: the very next day
    ],
)
def test_the_window_restarts_on_the_first_monday_after_the_deploy(deploy_day, start):
    assert m.restart_start(deploy_day) == start and start.weekday() == 0
    w = m.Window(start=start, restarted_from=m.WINDOW_START, reason=m.RESTART_REASON, recorded_on=deploy_day)
    assert w.end == start + timedelta(weeks=8) - timedelta(days=1) and w.end.weekday() == 6
    assert w.report_day == w.end + timedelta(days=1)
    assert w.week_of(start - timedelta(days=1)) == 0 and w.week_of(start) == 1 and w.week_of(w.end) == 8
    assert not w.in_window(deploy_day)  # published before the restart: not judged
    assert w.in_judged_weeks(start) and not w.in_judged_weeks(start + timedelta(weeks=6))
    assert w.completed_weeks(start + timedelta(weeks=1)) == 1
    assert "Window restarted" in w.restart_note() and m.RESTART_REASON in w.restart_note()


def test_a_restart_moves_only_the_dates():
    # Thresholds, the decision rule and the judged-video definition stay as spec 0021 wrote them.
    test_window_constants_match_spec()
    assert len(m.THRESHOLDS) == 4 and len(m.DECISION_RULE) == 4
    assert m.ORIGINAL.start == m.WINDOW_START and m.ORIGINAL.end == m.WINDOW_END
    assert m.ORIGINAL.report_day == m.REPORT_DAY and m.ORIGINAL.restart_note() is None
    assert m.week_of(date(2026, 12, 21)) == m.ORIGINAL.week_of(date(2026, 12, 21)) == 2
