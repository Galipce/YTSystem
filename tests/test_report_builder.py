from datetime import datetime, timezone

from services.report_builder.builder import PILOT_THRESHOLD, _render_markdown
from shared.models import NicheScore, PolicyUpdate, TrendSnapshot


def _score(niche: str, total: float) -> NicheScore:
    return NicheScore(
        niche=niche,
        geo="US",
        demand_score=50,
        competition_score=50,
        rpm_score=50,
        producibility_score=50,
        policy_risk_score=50,
        multilingual_score=50,
        total_score=total,
    )


def test_render_marks_pilot_eligible_niche():
    scores = [_score("finance_markets_weekly", PILOT_THRESHOLD + 5), _score("tech_ai_weekly", PILOT_THRESHOLD - 20)]
    markdown = _render_markdown(scores, [], [])

    assert "finance_markets_weekly" in markdown
    assert "Action:** finance_markets_weekly (US) clear" in markdown


def test_render_handles_empty_data():
    markdown = _render_markdown([], [], [])
    assert "No niche_analyzer run yet" in markdown
    assert "No trend data collected" in markdown
    assert "No new platform/policy updates" in markdown


def test_render_includes_trend_and_policy_rows():
    trend = TrendSnapshot(source="google_trends", geo="US", category="finance", keyword="budgeting app", metric_type="rising_pct", value=250.0)
    policy = PolicyUpdate(source="youtube_blog", title="Policy update", url="https://blog.youtube/x", published_at=datetime.now(timezone.utc))
    markdown = _render_markdown([], [trend], [policy])
    assert "budgeting app" in markdown
    assert "Policy update" in markdown
