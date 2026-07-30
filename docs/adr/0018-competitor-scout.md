# ADR 0018: competitor_scout — structural pattern signal from real high-performing videos

**Status:** Accepted
**Date:** 2026-07-30

## Context

CLAUDE.md section 4 always planned a `competitor_scout` service; it was
never built. Prompted by a direct question: should we write scripts
ourselves, or search YouTube for what's actually working (>=1M views,
recent) and adapt it? CLAUDE.md section 2 is unambiguous - reusing
another creator's material is forbidden, and doing so is also exactly
what YouTube's Inauthentic/Reused Content policy targets. But there's a
real, safe version of "learn from what's working": the *structural*
shape (hook type, pacing/beat outline) rather than the content
(transcript, wording, specific examples).

## Decision

- New `competitor_scout` service, two phases, one candidate per run
  (mirrors `originality_gate`/`quality_gate`'s pick-one pattern):
  1. **Discovery**: rotates `config/sub_niches.yaml` (least-recently-
     scouted first), searches YouTube (`search.list`, `order=viewCount`,
     `publishedAfter`=90 days ago - `shared/youtube_client.py`'s
     `search_videos` gained these as new optional params), keeps the
     highest real view count (`videos.list`) that clears 1,000,000 and
     isn't already scouted.
  2. **Analysis**: submits the oldest undiscovered-analysis candidate to
     VidPulse for real (`shared/vidpulse_client.py`, same client
     `quality_gate` and the dashboard's `/vidpulse` page use) and stores
     **only** `hook_type` and `structural_pattern` (summary + beat
     labels/timing) plus `pulse_score` - never the transcript,
     `alt_hook_lines`, `risky_regions`, or `seo` fields VidPulse's
     analysis also returns. This is enforced at the schema level
     (`CompetitorInsight` has no transcript/wording column at all), not
     just by instruction - the data literally can't leak downstream.
- `idea_gen` reads recent analyzed rows as a 4th context source
  (alongside trend/policy/performance-lesson context), explicitly framed
  in `prompts/idea_gen/v1.md` as "shape guidance only, never content" -
  it never sees another video's actual words.
- Quota cost: ~1 `search.list` (100 units) + 1 `videos.list` (~1 unit)
  per day, only when discovery actually runs (i.e., nothing pending
  analysis) - negligible against the 10,000/day budget.
- Scheduled early (02:00, well before `idea_gen`'s 06:00) since the
  analysis phase can take up to VidPulse's ~90-minute ceiling.

## Consequences

- No video is retroactively affected - this only informs *future*
  briefs, starting whenever the first `CompetitorInsight` row reaches
  `"analyzed"`.
- A competitor video longer than VidPulse's own ~10-minute cap, or one
  VidPulse otherwise fails to process, just gets `status="failed"` and
  is skipped - not retried automatically.
- If this signal ever starts visibly steering briefs toward angles that
  aren't independently grounded in `config/psychology_sources.yaml`,
  that's a prompt problem to tighten, not a data problem - the guardrail
  is explicit in `prompts/idea_gen/v1.md`: ignore the pattern if it
  doesn't genuinely fit an independently-grounded concept.
