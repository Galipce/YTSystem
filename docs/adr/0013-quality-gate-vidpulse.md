# ADR 0013: quality_gate — VidPulse as a hard publish gate

**Status:** Accepted
**Date:** 2026-07-27

## Context

User instruction (2026-07-27, verbatim): "Pipelineda vidpulse yapılan
videolara geçerli score vermediği sürece yayınlanmayacak kesin kararı
ekle" — a video must never be publishable unless the sibling VidPulse
tool gives it a passing Pulse Score. VidPulse (separate repo/deployment,
`docker.galipbadem.com:8001`) already produces a real, non-stubbed 0-100
Pulse Score (hook/retention/rhythm/clarity/audio/SEO sub-scores) via its
own ffmpeg+ASR+scene-detection+Claude pipeline - this ADR is about wiring
it into YTSystem as an enforced gate, not building the scoring itself.

## Decision

- New `quality_gate` service, modeled directly on `originality_gate`'s
  established pattern: pick the oldest video whose gate hasn't run yet
  (`vidpulse_score IS NULL`), run the real check, and set the score field
  regardless of outcome so it's never re-picked up - pass or fail is
  final without a human/rework step resetting it (matching
  `originality_score`'s reset-to-NULL-to-retry convention).
- Runs on `ASSEMBLED` videos (independent of `thumbnail_gen` - both are
  gates on the assembled video, running in parallel, since VidPulse's
  real analysis is the slowest step in the whole pipeline at 30-90
  minutes on this VPS's CPU-only ASR).
- **Pass** (`pulse_score >= vidpulse_score_threshold`, default 65.0,
  `shared/config.py`): video stays `ASSEMBLED`, now with
  `vidpulse_score`/`vidpulse_report_url` set - this is the literal
  unblock signal `metadata_gen`'s query now also requires
  (`Video.vidpulse_score.is_not(None)`), so nothing reaches the review
  gate or `uploader` without it.
- **Fail**: video moves straight to `REJECTED` - the same terminal state
  a human reviewer's rejection produces - with the score and report URL
  recorded in the state-transition reason. This is the actual enforcement
  of "yayınlanmayacak kesin karar": a failing video cannot silently sit
  in limbo or get manually re-approved around the gate, it's rejected
  exactly like a human said no.
- A VidPulse-side error (network, timeout, VidPulse itself erroring)
  does **not** set `vidpulse_score` - the job raises and arq retries
  later. Only a real completed analysis (pass or fail) permanently gates
  a video; a transient outage must never permanently block a video that
  was never actually scored.
- Threshold chosen at 65.0: the one real analysis run this session
  (pre-CTA/pre-metadata-gen video) scored 80.1 - comfortably above 65,
  leaving room for weaker-but-acceptable videos without rubber-stamping
  everything. Revisit once more real scores accumulate.

## Consequences

- Pipeline latency increases materially: `metadata_gen`'s scheduler slot
  moved from 09:00 to 10:30 to give `quality_gate` (08:45) real room to
  finish VidPulse's slow analysis first.
- `shared/vidpulse_client.py` is the one new cross-repo dependency in
  this codebase - a plain HTTP client against VidPulse's public API, no
  shared auth/database - if VidPulse's deployment moves or its API
  shape changes, this is the only file that needs to know.
