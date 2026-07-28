# ADR 0014: manual VidPulse analysis in the YTSystem dashboard, Turkish result

**Status:** Accepted
**Date:** 2026-07-27

## Context

User instruction (2026-07-27): make VidPulse do analysis via a YouTube
link or a manual video upload, and show the result on the dashboard in
Turkish. VidPulse's own API already supports both ingestion paths
(`POST /v1/videos` accepts `file` or `source_url`) - this is about
exposing that from YTSystem's own dashboard (not VidPulse's UI) so the
user never has to leave it, and about presenting the result in Turkish
since VidPulse's own report/UI is English (it analyzes English-language
content for an English-speaking-audience channel).

## Decision

- New `dashboard/app/vidpulse.py` router (mounted into `dashboard/app/main.py`),
  reusing `shared/vidpulse_client.py` - the exact same client
  `quality_gate` uses for the automated pipeline gate, now given a second,
  ad-hoc caller.
- `GET /vidpulse` - a form: paste a YouTube link OR upload a file.
  `POST /vidpulse/analyze` - submits to VidPulse (`submit_video` or the
  new `submit_video_url`), starts the analysis, and **redirects**
  immediately to `GET /vidpulse/{analysis_id}` - it never blocks an HTTP
  request on VidPulse's real 30-90 minute analysis.
- `GET /vidpulse/{analysis_id}` - no new YTSystem-side storage: VidPulse's
  own `analysis_id` is the persistent handle (its own DB already has
  everything), so this route is just a live proxy. While the analysis is
  running it renders a "still processing" page with a `<meta
  http-equiv="refresh" content="30">` (simplest correct choice - v1
  explicitly has no websocket/progress channel to hook into, see
  VidPulse's own ADR 0002). Once `status == "done"`, one real Claude call
  (`prompts/vidpulse_dashboard/v1.md`) translates/localizes the existing
  report (never inventing a new number/claim) into a Turkish structured
  summary and the page renders that alongside the raw sub-scores and a
  link out to VidPulse's own (English) full report.
- `status == "failed"` and network-error cases render distinct Turkish
  error states rather than a raw 500/traceback.

## Consequences

- `dashboard` now needs `python-multipart` (file uploads) and a copy of
  `prompts/` in its Docker image - both added.
- The Turkish translation is regenerated on every page view after
  completion (no caching) - acceptable for an ad-hoc/manual feature at
  this volume; would need caching if this became a frequently-reloaded
  page.
- This is a second, independent VidPulse caller from `quality_gate` -
  both go through the same `shared/vidpulse_client.py`, so if VidPulse's
  API shape changes, only that one file needs updating for both.
