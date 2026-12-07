# ADR 0021 — Gate-first niche evaluation replaces the BR-11 weighted score

- Status: Accepted
- Date: 2026-12-07

## Context
BR-11 ranked niches with a weighted average (demand 25 · competition 20 · RPM 20 · producibility 15 ·
policy 10 · multi-language 10, pilot at ≥ 70). Its own track record refutes it:
`psychology_behavior_daily` scored 74.9 (71.4–75.2 in all six countries) on 2026-07-24, became Mind
Patterns, and the channel's long videos got 0–14 views. Sourced research on 2026-12-06 put the same
niche at 58. Causes, from `services/niche_analyzer/scorer.py` and `config/niches.yaml`:

1. 35% of the weight (producibility, policy risk, multi-language) is hand-typed constants. They added
   ~27 points to psychology on their own, so the estimate confirmed itself.
2. Competition = mean subscribers of the top 5 results ÷ a linear 5M cap. Almost every niche looks
   "weak" (500K average → 90), and one giant channel is invisible as a moat.
3. Demand mixes two scales: Google Trends rising % (momentum) or, when Trends 429s, mean views of the
   top 5 results. The same niche scores differently depending on which source answered.
4. It never measures what the governing goal (`docs/domain.md`) needs: is there an AI-made channel
   that earns, does the audience sit in high-CPM countries, do small channels get views.
5. Policy is a 10% weight, so a policy problem can be outscored. YPP acceptance is a precondition.
6. Multi-language scalability (10%) does not serve the high-CPM English goal.
7. The feedback loop from real channel metrics was never connected.

The hand-scored 72/67 ranking in `data/strategy_report_2026-12-06-ideas.md` used the same weights and
shares the flaws; the gaps between ideas are inside subjective scoring noise.

## Decision
Niches and formats are evaluated in three steps, and no weighted total decides anything:

1. **Gates (all must pass; each is PASS / FAIL / OPEN with a cited source):**
   - G1 AI-made and earning: at least one channel with AI narration or visuals in this niche × format
     shows strong earning evidence (Join, paid-promotion disclosure, named sponsor).
   - G2 High-CPM audience: the topic serves residents of high-CPM countries (US, CA, GB, AU, NZ, IE),
     or measured geography shows it.
   - G3 Policy fit: the format matches an explicitly allowed pattern in YouTube's monetization policy
     and needs no persona, re-used footage or template look.
2. **Evidence of demand (measured, not estimated):** small channels (< 50K subs) whose last-90-day
   views ≥ 5× subscribers, number of channels with Join, number of distinct sponsors. Used to order
   candidates that pass the gates.
3. **Pilot decides:** 4 videos, then the thresholds in `docs/roadmap.md` on real Studio data. Miss →
   pause the niche. Real metrics feed back into step 2.

An OPEN gate can only be closed by a zero-cost desk test or by a pilot, never by assumption. The
hand-typed constants in `config/niches.yaml` are removed when `niche_analyzer` is rebuilt (own spec).

## Consequences
- Buys: decisions trace to evidence; a policy or audience problem can no longer be averaged away;
  the scorer stops recommending niches nobody watches.
- Costs: fewer candidates pass, and most start OPEN until a pilot runs. `niche_analyzer`,
  `niche_scores`, the dashboard niche table and `report_builder` must change (spec + migration).
  Until then the existing score is informational only.

## Alternatives considered
- **Re-tune the weights / caps:** still lets a hand-typed constant or high RPM outvote a failed
  precondition; the 74.9 → 0 views result came from the structure, not one weight.
- **Pure pilot, no desk evaluation:** each pilot costs owner review time (20–30 min per video); gates
  filter out ideas whose failure is already visible from outside.

## Revisit triggers
- Two pilots that passed all gates both fail their thresholds → the gates miss something.
- YouTube changes the monetization or inauthentic-content policy.
- Enough own channel data exists to fit a model on real outcomes.
