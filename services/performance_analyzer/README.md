# performance_analyzer

Reads each `UPLOADED`/`PUBLISHED` video's real `"7d"` `VideoAnalytics` row
(from `analytics_collector`) and asks Claude
(`prompts/performance_analyzer/v1.md`) to classify why it under/
overperformed: `hook`, `thumbnail`, `topic`, `retention_pacing`,
`no_significant_issue`, or `insufficient_data` — never forced into a
false-confident diagnosis on thin data.

- One real Claude call per video, reasoning over the actual numbers
  (views, CTR, average view percentage, retention curve, traffic
  sources) plus the video's sub-niche/concept/script opening — never
  invents a number not present in the real analytics row.
- Writes one `PerformanceLesson` row (classification, confidence 0-1,
  Turkish `reasoning` + `suggested_action` for the dashboard) and moves
  the video to `ANALYZED` — the pipeline's terminal state.
- `idea_gen` reads recent `PerformanceLesson` rows as extra context so
  the next brief in a sub-niche can actually learn from what happened
  (CLAUDE.md section 6's feedback loop).
- Only processes a video once a `"7d"` analytics row exists — no video
  gets classified before it has actually had a week to accumulate data.

Runs as its own arq worker on the `performance_analyzer` queue;
scheduler checks once daily, after `analytics_collector`.

Run locally: `docker compose up performance_analyzer`
