# ADR 0012: analytics_collector + performance_analyzer — the CLAUDE.md §6 feedback loop

**Status:** Accepted
**Date:** 2026-07-27

## Context

CLAUDE.md section 6 specifies: pull real YouTube Analytics at +48h and
+7d after publish (CTR, average view duration/percentage, retention
curve, traffic sources, subscriber conversion), classify why a video
under/overperformed (hook, thumbnail, or topic), and feed that back into
`idea_gen` as a structured lesson. Neither existed before this change;
`uploader` only got the video onto YouTube (`UPLOADED`), with nothing
downstream.

## Decision

- **`analytics_collector`**: new arq service. Windows are anchored to a
  new `Video.uploaded_at` column (set by `uploader` at upload time, not
  reused from `updated_at` - that field gets touched by any later state
  transition and would silently break the window math). For each
  `UPLOADED`/`PUBLISHED` video, once `now >= uploaded_at + 48h` (or
  `+7d`), pulls real data via a new `YouTubeClient.get_video_analytics`
  method against `youtubeanalytics.googleapis.com` (a genuinely separate
  API + quota system from the Data API - **not** run through
  `shared/quota.py`'s 10,000/day budget). Writes one `VideoAnalytics` row
  per `(video, window)`, unique-constrained so re-runs are idempotent.
- **`performance_analyzer`**: new arq service. Once a video's `"7d"`
  `VideoAnalytics` row exists, one real Claude call
  (`prompts/performance_analyzer/v1.md`) reasons over the actual numbers
  (never invented) plus the video's sub-niche/concept/script opening, and
  classifies: `hook` / `thumbnail` / `topic` / `retention_pacing` /
  `no_significant_issue` / `insufficient_data` — the last two exist
  specifically so the model isn't forced into a false-confident diagnosis
  on solid or too-thin data. Writes one `PerformanceLesson` row (Turkish
  reasoning + suggested action, for the dashboard) and moves the video to
  `VideoState.ANALYZED` — the pipeline's terminal state.
- **`idea_gen`** now reads the last 5 `PerformanceLesson` rows as
  additional prompt context (`_recent_lessons_context`), and
  `prompts/idea_gen/v1.md` explicitly instructs treating them as ground
  truth to act on, not generic advice — this is what actually closes the
  loop CLAUDE.md asks for, not just collecting the data.
- Both new services run as their own arq workers/queues, triggered daily
  by `scheduler` (21:00 and 21:30, after `uploader`'s 20:00 check) - the
  windows aren't a fixed daily slot to hit precisely, so a once-a-day
  check never misses a window by more than a day.

## Consequences

- No video in this pipeline has yet reached +7d post-upload as of this
  ADR (the first real test upload just happened - see ADR 0010/the
  uploader test), so `performance_analyzer` has nothing to classify yet
  and the idea_gen feedback loop is currently a no-op in practice. Both
  services are correct and will activate automatically once real data
  accumulates - not simulated/stubbed to look active prematurely.
- `publisher` (unlisted→public promotion, geo-aware timing per CLAUDE.md
  §5.3) remains the one unbuilt Phase 2 roadmap piece.
