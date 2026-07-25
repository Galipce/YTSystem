# ADR 0007: Long-tail sub-niches, thumbnail_gen, CTA clip

**Status:** Accepted
**Date:** 2026-07-26

## Context

Reviewing the first real generated video (via VidPulse's analysis and
direct feedback), the user raised four product decisions:

1. `psychology_behavior_daily` alone is too broad to rank/get recommended
   for a brand-new channel with zero watch-history — needs specific,
   long-tail search-intent buckets (depression, school failure, work
   failure, etc. — examples, not a fixed list).
2. Script examples should feel like specific real-life scenarios, but
   must stay fully fictional/original (no real people's stories — CLAUDE.md
   section 2's reused-content rule still applies).
3. Thumbnails need an eye-catching AI-generated image + a 1-2 word bold
   title, per CLAUDE.md's not-yet-built `thumbnail_gen`.
4. A standard like/comment/subscribe CTA clip (`assets/cta.mp4`, already
   supplied) should be appended to every long-form video. Long-form stays
   the priority; Shorts CTA handling is explicitly deferred.

## Decision

- `config/sub_niches.yaml`: 10 starting long-tail buckets (depression,
  school failure, work failure, procrastination, social anxiety, breakup/
  heartbreak, imposter syndrome, burnout, perfectionism, loneliness).
  `idea_gen` now requires a `sub_niche` field (schema-enum-constrained
  against this file), rotates toward whichever appeared least recently,
  and must weave that sub-niche's real-world situation into the title —
  not just the broad "psychology" framing. New `videos.sub_niche` column.
- `script_gen`'s "Concept explained"/"Real-world resonance" instructions
  now require concrete, lived-moment specificity in the illustrative
  example (sensory/contextual detail) and require grounding it in the
  brief's specific `sub_niche` situation — while explicitly reaffirming
  the example must be fully fictional, never a sourced real testimonial.
- New `services/thumbnail_gen`: picks the oldest `ASSEMBLED` video with no
  thumbnail, asks Claude for a 1-3 word punchy hook + an image prompt,
  generates the image via Kie.ai (same `nano-banana-2` adapter as
  `asset_gen`), burns the text in with Pillow (bold, stroke outline,
  auto-shrink-to-fit) at 1280x720. New `videos.thumbnail_path` column. No
  new state — thumbnail is one input to the not-yet-built
  `metadata_gen`/review step, not a state-machine milestone.
- `assembler` appends a re-encoded copy of `assets/cta.mp4` (matched to
  the scene clips' fps/codec so the concat demuxer's `-c copy` still
  works) to the end of every long-form `video.mp4`. Not added to
  `shorts.mp4` — Shorts CTA handling is deferred per the user's own
  stated priority (long-form first).

## Consequences

- `idea_gen`'s LLM call now needs `config/sub_niches.yaml` in its system
  prompt (small, cheap addition) and validates `sub_niche` via JSON-schema
  enum, so an invalid/hallucinated sub-niche name is a hard schema
  failure, not a silent drift.
- `thumbnail_gen` is a 12th container; light dependency footprint
  (Pillow + a font package only, no ML weights) unlike `originality_gate`/
  `asset_gen`/`assembler`.
- The CTA clip's encoding must be kept in sync if `assets/cta.mp4` is ever
  replaced — `_prepare_cta_clip` re-encodes on every run, so a source
  swap needs no assembler code change, just the file.
