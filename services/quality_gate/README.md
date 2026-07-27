# quality_gate

**Hard rule (explicit user instruction, 2026-07-27): no video may reach
the human review gate/uploader unless VidPulse gives it a passing Pulse
Score.** This is enforced here, not as a soft suggestion.

- Picks the oldest `ASSEMBLED` video with `vidpulse_score IS NULL`
  (mirrors `originality_gate`'s "score being set marks it processed"
  pattern - never re-picks a video up once gated, pass or fail).
- Submits the real assembled `video.mp4` to VidPulse
  (`shared/vidpulse_client.py`, a sibling deployment on the same VPS,
  `docker.galipbadem.com:8001`) via its real `/v1/videos` ->
  `/v1/videos/{id}/analyze` -> poll `/v1/analyses/{id}` flow, and waits
  (up to 90 minutes - VidPulse's CPU-only ASR/scene-detection pipeline is
  genuinely slow) for a terminal `done`/`failed` status.
- If `pulse_score >= settings.vidpulse_score_threshold` (default 65.0,
  `shared/config.py`): video stays `ASSEMBLED` with `vidpulse_score` and
  `vidpulse_report_url` now set - this is what unblocks `metadata_gen`
  (its query now also requires `vidpulse_score IS NOT NULL`).
- If it fails to clear the threshold: video moves to `REJECTED` — the
  same terminal state a human reviewer's rejection produces — with the
  VidPulse score and report link recorded in the state-transition reason,
  so it's visible why.
- A VidPulse-side error/outage does **not** set `vidpulse_score` (the
  exception propagates and arq retries the job later) - only a real
  completed analysis (pass or fail) permanently gates a video. This is
  deliberate: a transient VidPulse outage should retry, not permanently
  block a video that was never actually scored.

Runs as its own arq worker (`quality_gate` queue) with a 95-minute job
timeout (arq's 300s default would kill mid-analysis). Scheduler triggers
it once daily, before `metadata_gen`'s slot.

Run locally: `docker compose up quality_gate`
