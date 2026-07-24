# ADR 0003: Trend-reactive category format + multi-country scoring

**Status:** Accepted
**Date:** 2026-07-24

## Context

M1's first real run (US-only, 8 static evergreen topic verticals like
"finance" and "history_documentary") never produced a candidate clearing
CLAUDE.md §5.2's 70-point pilot threshold, and user feedback identified
two problems with the original design:

1. **Format, not topic.** Since videos are AI-produced, the channel's
   *format* should be built to consume `trend_collector`'s weekly output
   directly (this week's market move, this week's AI release, this
   week's viral story) rather than picking a fixed evergreen topic that
   doesn't naturally refresh — the latter also risks CLAUDE.md §2's
   originality/repetitious-content guardrail more than a genuinely
   trend-reactive format does.
2. **Single-country ceiling.** Scoring only US narrowed the RPM/geo factor
   to one data point. The user asked to widen the search to the 5-6
   highest-RPM countries instead.

## Decision

- Replace the 8 static niches with **4 trend-reactive content-format
  categories** (`finance_markets_weekly`, `tech_ai_weekly`,
  `trending_culture_news`, `true_crime_mystery_weekly`) in
  `config/niches.yaml` — each a stable weekly production format whose
  specific subject comes from live trend data, not a fixed topic list.
- Score every category against **6 English-language, top-RPM countries**
  (US, AU, CA, NZ, IE, GB — sourced via web search, cited in
  `config/rpm-benchmarks.yaml`) instead of US only. `niche_scores.geo`
  already existed for this; no schema change needed.
- RPM factor becomes **base US RPM per category × country multiplier**
  (`config/rpm-benchmarks.yaml`), not an independently measured RPM per
  (category, country) pair — that would need far more sourcing than is
  practical right now. Documented as an approximation to replace with
  real Analytics data later (CLAUDE.md §5.4).
- `niche_analyzer` now scores 4 × 6 = 24 combinations per run (~102
  quota units each via the existing single `search.list` call reused for
  both competition and demand-fallback — see the 2026-07-24 demand-proxy
  fix) — well inside the 10,000/day budget at a daily cadence.

## Consequences

- `report_builder` and the dashboard now show a `geo` column everywhere
  scores appear, since niche identity alone no longer determines RPM.
- English-only keyword reuse across all 6 countries is a deliberate
  simplification — non-English markets (initially considered: Norway,
  Switzerland, Germany) were dropped specifically to avoid a
  keyword-language mismatch degrading the search-based signals. Real
  localization is Phase 2 scope (CLAUDE.md §6).
- `trend_collector` now loops Google Trends + YouTube trending collection
  across all 6 geos (previously US-only); quota/pytrends-load impact is
  proportionally larger but still small (6 `videos.list` calls/run for
  YouTube trending; pytrends calls cost no API quota).
