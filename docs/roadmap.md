# Roadmap — from paused channels to earning ones

Date: 2026-12-07 · Method: ADR 0021 (gates → evidence → pilot) · Goal: `docs/domain.md` "Governing goal".
Thresholds marked *(proposed)* are design choices awaiting the owner's approval.

## Where the candidates stand (ADR 0021 gates, evidence from `data/strategy_report_2026-12-06-ideas.md`)

| Candidate | G1 AI-made & earning | G2 High-CPM audience | G3 Policy fit | Open gate closed by |
|---|---|---|---|---|
| Delta Ledger (AI/tech economy reality check, reset format) | OPEN: no AI-made earning example found; a rival advertises "hand-drawn" | PASS (weak): US-centred topics | PASS: sourced analysis | Pilot |
| US retirement & benefits explainers | OPEN: no AI-made earning example found | PASS (strong): US-only topics, Medicare sponsors | PASS with conditions: no persona, AI voice disclosed, no "$1,400 payment" titles | Desk test, then pilot |
| AI series, format A (fixed cast drama) | PASS: several AI-labelled channels with Join | OPEN: no geography evidence, Entertainment RPM ~$2.4 | PASS: "series following a set of characters" is explicitly allowed | Desk test, then pilot geography |
| Mind Patterns (psychology) | FAIL: small channels ~0 views, giants dominate | PASS | Risk: repeated topic uploads | Paused, not deleted |

No candidate passes every gate today, so no full launch: each surviving one goes through a pilot.

## Phase 0 — Decisions and clean-up ($0, VPS not needed)
1. **Compliant model stack**: text on the owner's Claude subscription (ADR 0023, spec 0003) + Kokoro-82M (spec 0004) +
   Haiku vision after a benchmark (spec 0005); ADR 0022 (`data/strategy_report_2026-12-06-stack.md`).
2. **Channel clean-up in YouTube Studio (owner, manual):** Delta Ledger — set the duplicate
   "YouTube's New AI Label Rule Is Quietly Relying on the Honor…" upload to private; retitle the
   "Quietly" titles so no word repeats across the last 15. Mind Patterns — keep one of the three
   "dream incorporation" videos public, set the other two to private.
3. **Spec: rebuild `niche_analyzer` per ADR 0021** — gates + measured evidence, remove the
   hand-typed constants, dashboard and weekly report follow.

## Phase 1 — Desk tests ($0, can run now with yt-dlp)
1. **Retirement & benefits:** 5 queries × top 30 results; pass = ≥ 3 channels < 50K subs with
   90-day views ≥ 5× subs, ≥ 2 channels < 100K with Join, ≥ 3 distinct sponsors. Plus one script
   written, not published: human fact-check ≤ 30 min, zero number errors.
2. **AI series:** chosen sub-genre, top 30 results; pass = ≥ 20 distinct channels, ≥ 3 channels
   < 50K subs with views/subs ≥ 5×, ≥ 2 with Join. Also look for geography hints (comment
   languages, sponsor countries).
3. **Delta Ledger baseline:** owner reads 28-day impressions and CTR of the last 15 long videos in
   Studio. Median impressions < 200 → distribution problem, clean-up first; CTR < 2% → packaging.

## Phase 2 — Production line (needs Phase 0.1)
1. Build the stack migration; Haiku vision benchmark before it replaces the relevance/coherence check.
2. Owner approves Kokoro voice samples.
3. Spec: `originality_gate` also blocks topic repeats (title/topic similarity against the channel's
   own past uploads), not only script embeddings.
4. Restart the VPS in the safe order (`docs/current-state.md`), dashboard credentials set.

## Phase 3 — Pilots (one at a time, order: Delta Ledger → retirement → AI series)
- 4 videos per pilot, Delta Ledger at 10–15 min, ≤ 2 uploads a week, source list in every description,
  20–30 min owner review per video.
- Pass *(proposed)*: within 7 days at least 1 of 4 reaches ≥ 500 views, average view percentage
  ≥ 35%, and ≥ 50% of views from G2 countries. Miss → pause that niche.
- The pilot's real numbers close the OPEN gate and feed the rebuilt `niche_analyzer`.

## Phase 4 — Scale what passed
- Steady cadence on passing channels; YPP application when eligible (1,000 subs + 4,000 public
  watch hours, or the Shorts route), with the last uploads free of repeats.
- Only then consider a second format or channel.
