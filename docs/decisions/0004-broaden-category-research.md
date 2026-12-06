# ADR 0004: Broaden category research before merging any of them

**Status:** Accepted
**Date:** 2026-07-24

## Context

ADR 0003's redesign scored 4 categories US-only-adjacent across 6
countries; `finance_markets_weekly`/US landed at 69.3, just under the
70-point pilot threshold. The user liked this direction but pushed back
twice:

1. Asked to look beyond finance for other high-RPM, AI-producible, daily-
   sustainable categories (not just merge finance+tech on the scorer's
   own judgment).
2. After a round of web research surfaced AI & Technology ($15-35 RPM),
   Education & Science (~$10 median RPM), and Psychology/Human Behavior
   (~$7 RPM, low competition) as strong candidates, the user asked to
   **score everything empirically instead of picking a merge in
   advance** — "hepsini skorlayıp gerçek veriyle karşılaştıralım."

## Decision

Replace the pre-merged `business_tech_daily` / `culture_mystery_daily`
pair (a same-session, since-reverted intermediate step) with **6 distinct
daily-format categories**, each scored independently across all 6
countries: `finance_markets_daily`, `ai_tech_daily`,
`science_discovery_daily`, `psychology_behavior_daily`,
`trending_culture_daily`, `true_crime_mystery_daily`. No merging happens
until real `niche_analyzer` output shows which ones are actually strong —
merging is a decision for after the data, not before it.

RPM sources conflict noticeably across aggregator sites for some
categories (finance cited anywhere from $9-11 to $28-40 depending on the
source) — `config/rpm-benchmarks.yaml` widens the band rather than
picking one source silently, and cites all sources used.

## Consequences

- `niche_analyzer` now scores 6 × 6 = 36 combinations per run (~102
  quota units each), still well inside the 10,000/day budget.
- Whatever categories end up highest-scoring become the candidates for a
  user-approved merge into one daily-production channel concept — that
  merge decision is the next step after this run, not part of this ADR.
