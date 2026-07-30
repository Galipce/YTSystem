# competitor_scout

Finds real, high-performing videos (>=1,000,000 views, published in the
last 90 days) in this channel's niche and learns their **structural**
pattern via VidPulse — hook type, beat/pacing outline, Pulse Score.
**Never the transcript, wording, or specific examples** — CLAUDE.md
section 2 forbids reusing another creator's material, and this is
designed so it structurally can't: only `hook.type` and
`structural_pattern` (summary + beat labels/timing) are ever pulled out
of VidPulse's analysis and stored, never `alt_hook_lines`,
`risky_regions`, `seo`, or the transcript.

## How it runs

One candidate at a time, mirroring `originality_gate`/`quality_gate`'s
pick-one-and-go pattern:

1. **Discovery** (fast, ~1 `search.list` call/day): rotates through
   `config/sub_niches.yaml` (least-recently-scouted first), searches
   YouTube ordered by view count within the last 90 days, keeps the
   highest real view-count result (via `videos.list`) that clears
   1,000,000 and isn't already scouted. Inserted with `status="found"`.
2. **Analysis** (slow, up to ~90 min): the oldest `"found"` row is
   submitted to VidPulse for real (`shared/vidpulse_client.py` — same
   client `quality_gate` and the dashboard's `/vidpulse` page use).
   Extracts `hook_type`, `structural_pattern_summary`,
   `structural_pattern_beats`, `pulse_score`; marks `"analyzed"` (or
   `"failed"` if VidPulse errors or the video doesn't clear its own
   ≤10-min length cap).

Each run does at most one of these — if anything is pending analysis,
that's what happens; discovery only runs when the queue is empty, which
keeps quota cost to about one `search.list` call/day.

## Feeding into idea_gen

`idea_gen` reads recent `CompetitorInsight` rows (analyzed only) as
additional prompt context — a real signal about what hook types/pacing
shapes are actually landing in this niche right now, alongside its
existing trend/policy/performance-lesson context. The prompt explicitly
frames this as pattern inspiration, never content to imitate.

Runs as its own arq worker (`competitor_scout` queue) with a 95-minute
job timeout. Scheduler triggers it once daily.

Run locally: `docker compose up competitor_scout`
