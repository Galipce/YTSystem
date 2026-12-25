# analytics_collector

Pulls real YouTube Analytics data (`shared/youtube_client.py`'s
`get_video_analytics`) for every `UPLOADED`/`PUBLISHED` video, at the
`+48h` and `+7d` marks after each cut goes public: the long-form's and the
Short's own publish slot, or `Video.uploaded_at` without one.

- Each due window is fetched once (a `video_id, window` uniqueness
  constraint plus `on_conflict_do_nothing` makes re-runs a no-op if the
  scheduler fires more than once on the day a window becomes due).
- Captures: views, likes, comments, average view duration/percentage,
  subscribers gained, impressions + CTR, traffic-source breakdown, and
  the audience-retention curve (`elapsedVideoTimeRatio` vs
  `audienceWatchRatio`) — a real report per row, not a single call, since
  YouTube Analytics splits these across different report shapes.
- The YouTube Analytics API (`youtubeanalytics.googleapis.com`) is a
  separate API/quota system from the Data API — **not** gated through
  `shared/quota.py`'s 10,000/day Data API budget.
- A video with too little data for a given report (e.g. brand new, low
  views) just gets that one field/report empty — one failing report never
  blocks the rest.

`performance_analyzer` reads the `"7d"` row to classify why a video
under/overperformed.

Runs as its own arq worker on the `analytics_collector` queue; scheduler
checks once daily.

Run locally: `docker compose up analytics_collector`
