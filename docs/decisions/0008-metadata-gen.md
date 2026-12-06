# ADR 0008: metadata_gen — real chapter timestamps, LLM only writes labels

**Status:** Accepted
**Date:** 2026-07-26

## Context

CLAUDE.md section 6 specifies `metadata-gen`: title (≤60 chars, keyword
front), description (first 2 lines critical), chapters, and A/B
title/thumbnail pairs for YouTube's Test & Compare feature. This is the
last automated pipeline stage before the not-yet-built human review gate.

## Decision

- `services/metadata_gen` picks the oldest `ASSEMBLED` video that already
  has a `thumbnail_path` (thumbnail_gen has run) and no metadata yet.
- One Claude call produces 2 title variants (different angles, not
  synonym swaps), a description, tags, and chapter *labels* anchored to
  scene indices from `assets_manifest` — but **never chapter timestamps**.
  Timestamps are computed afterward by `ffprobe`-ing each scene's real
  audio file and summing durations, so `metadata_chapters` always matches
  the actual assembled video instead of an LLM guess.
- `contains_synthetic_media` is set to `true` unconditionally — every
  video this pipeline produces is TTS + AI-generated imagery, so this
  isn't computed per-video, just recorded for the future `uploader` to
  read when setting YouTube Studio's AI-disclosure flag (CLAUDE.md
  section 2).
- Advances state straight to `PENDING_REVIEW` (not a separate
  `METADATA_READY` resting state — nothing automated happens between
  "metadata is ready" and "a human needs to look at it").

## Consequences

- New columns: `metadata_titles`, `metadata_description`, `metadata_tags`,
  `metadata_chapters` (all JSON/Text), `contains_synthetic_media`
  (boolean).
- `metadata_gen` needs `ffmpeg` (for `ffprobe` only) — same pattern as
  `assembler`'s duration checks.
- The human review gate (dashboard approve/reject, ADR 0009) and
  `uploader` are the remaining pieces of CLAUDE.md's Phase 2 pipeline;
  `uploader` not built yet.
