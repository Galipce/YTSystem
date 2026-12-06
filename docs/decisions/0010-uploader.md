# ADR 0010: uploader — resumable upload, unlisted by default

**Status:** Accepted
**Date:** 2026-07-27

## Context

CLAUDE.md's Phase 2 pipeline: `[HUMAN REVIEW GATE] → uploader → publisher
→ analytics-collector → performance-analyzer`. `uploader` is the first
piece that actually touches the real YouTube channel with a write action
that can't be trivially undone (a real upload), so scope and defaults
matter more here than in earlier services.

## Decision

- `services/uploader` picks the oldest `APPROVED` video (human-approved
  via `/review`), uploads the real `video.mp4` via a resumable upload
  (`shared/youtube_client.py`'s new `upload_video`/`set_video_thumbnail`),
  using `metadata_gen`'s output: first of the 2 A/B title variants (the
  second is for a human to set up as a Studio "Test & Compare" experiment
  manually - `videos.insert` has no field for that), description with
  real chapter timestamps appended in YouTube's auto-chapter text
  convention, tags, category "Education" (27), and
  `containsSyntheticMedia` from the flag `metadata_gen` already set.
- **`privacyStatus` defaults to `unlisted`** — explicit user direction:
  nothing this pipeline uploads goes public automatically. A human
  decides when/if to flip a video to public, in YouTube Studio, outside
  this system for now.
- `videos.insert` costs 1,600 quota units — tracked through the existing
  `shared/quota.py` gate like every other call (CLAUDE.md section 8), and
  is by far the single biggest line item against the 10,000/day budget.
- New `youtube_video_id` column; state moves `APPROVED` → `UPLOADED`.
- Scheduler checks once daily (20:00) — the human review gate is
  unpaced/manual, so this just no-ops on days nothing's been approved yet
  rather than needing a tighter schedule.

## Consequences

- `publisher` (flip unlisted → public, on a schedule/geo-aware timing per
  CLAUDE.md section 5.3) and `analytics_collector`/`performance_analyzer`
  are the remaining unbuilt Phase 2 pieces.
- The OAuth consent screen is still in Google's "Testing" mode (7-day
  refresh token expiry) — explicitly deferred by the user; `uploader`
  will start failing silently-ish (token refresh error) once that token
  expires if it's not addressed before then.
- No automatic public-scheduling logic exists yet — an `UPLOADED` video
  just sits unlisted until a human (or a future `publisher`) acts on it.
