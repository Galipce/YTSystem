"""Renders the weekly bulletin (CLAUDE.md section 5.4): trend changes,
niche scores, platform/policy news, action recommendations. Reads the
latest niche_analyzer run's scores + recent trend/policy signals.
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import func, select

from shared.db import get_session
from shared.models import NicheScore, PolicyUpdate, TrendSnapshot

BULLETINS_DIR = Path(__file__).resolve().parents[2] / "data" / "bulletins"
PILOT_THRESHOLD = 70.0
TOP_N = 5
LOOKBACK = timedelta(days=7)


async def _latest_niche_scores() -> list[NicheScore]:
    async with get_session() as session:
        max_computed_at = await session.scalar(select(func.max(NicheScore.computed_at)))
        if max_computed_at is None:
            return []
        result = await session.execute(
            select(NicheScore)
            .where(NicheScore.computed_at == max_computed_at)
            .order_by(NicheScore.total_score.desc())
        )
        return list(result.scalars().all())


async def _recent_trend_snapshots(limit: int = 10) -> list[TrendSnapshot]:
    since = datetime.now(timezone.utc) - LOOKBACK
    async with get_session() as session:
        result = await session.execute(
            select(TrendSnapshot)
            .where(TrendSnapshot.collected_at >= since)
            .order_by(TrendSnapshot.value.desc())
            .limit(limit)
        )
        return list(result.scalars().all())


async def _recent_policy_updates(limit: int = 10) -> list[PolicyUpdate]:
    since = datetime.now(timezone.utc) - LOOKBACK
    async with get_session() as session:
        result = await session.execute(
            select(PolicyUpdate)
            .where(PolicyUpdate.collected_at >= since)
            .order_by(PolicyUpdate.collected_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())


def _render_markdown(scores: list[NicheScore], trends: list[TrendSnapshot], policy: list[PolicyUpdate]) -> str:
    now = datetime.now(timezone.utc)
    lines = [
        f"# Weekly Bulletin — {now:%Y-%m-%d}",
        "",
        "## Top Niche Candidates",
        "",
    ]

    if not scores:
        lines.append("_No niche_analyzer run yet._")
    else:
        top = scores[:TOP_N]
        lines.append("| Niche | Country | Total | Demand | Competition | RPM | Producibility | Policy Risk | Multilingual | Pilot? |")
        lines.append("|---|---|---|---|---|---|---|---|---|---|")
        for s in top:
            pilot = "✅ yes" if s.total_score >= PILOT_THRESHOLD else "no"
            lines.append(
                f"| {s.niche} | {s.geo} | {s.total_score:.1f} | {s.demand_score:.1f} | {s.competition_score:.1f} "
                f"| {s.rpm_score:.1f} | {s.producibility_score:.1f} | {s.policy_risk_score:.1f} "
                f"| {s.multilingual_score:.1f} | {pilot} |"
            )
        lines.append("")
        eligible = [f"{s.niche} ({s.geo})" for s in top if s.total_score >= PILOT_THRESHOLD]
        if eligible:
            lines.append(f"**Action:** {', '.join(eligible)} clear the >= {PILOT_THRESHOLD:.0f} pilot threshold (CLAUDE.md 5.2).")
        else:
            lines.append(f"**Action:** none of this week's candidates clear the >= {PILOT_THRESHOLD:.0f} pilot threshold yet.")

    lines += ["", "## Recent Trend Signals (top by value, last 7 days)", ""]
    if not trends:
        lines.append("_No trend data collected this week._")
    else:
        for t in trends:
            lines.append(f"- [{t.source}] {t.keyword} ({t.category or 'n/a'}): {t.metric_type}={t.value:.1f}")

    lines += ["", "## Platform / Policy Updates (last 7 days)", ""]
    if not policy:
        lines.append("_No new platform/policy updates this week._")
    else:
        relevance_badge = {"high": "🔴 high", "medium": "🟡 medium", "low": "⚪ low"}
        for p in policy:
            lines.append(f"- [{p.source}] [{p.title}]({p.url})")
            if p.ai_summary:
                badge = relevance_badge.get(p.relevance or "", p.relevance or "n/a")
                lines.append(f"  - **Relevance:** {badge}")
                lines.append(f"  - {p.ai_summary}")

    lines.append("")
    return "\n".join(lines)


async def run_build() -> str:
    scores = await _latest_niche_scores()
    trends = await _recent_trend_snapshots()
    policy = await _recent_policy_updates()

    markdown = _render_markdown(scores, trends, policy)

    BULLETINS_DIR.mkdir(parents=True, exist_ok=True)
    iso_year, iso_week, _ = datetime.now(timezone.utc).isocalendar()
    path = BULLETINS_DIR / f"{iso_year}-W{iso_week:02d}.md"
    path.write_text(markdown, encoding="utf-8")

    return str(path)
