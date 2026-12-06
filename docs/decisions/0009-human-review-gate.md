# ADR 0009: Human review gate — dashboard, one-click approve/reject

**Status:** Accepted
**Date:** 2026-07-26

## Context

CLAUDE.md: "İlk 90 gün her video insan onayından geçer (dashboard'da tek
tık onay/ret+neden)." This is the gate between the fully-automated
pipeline (idea_gen → ... → metadata_gen) and the not-yet-built `uploader`.

## Decision

- Added `VideoState.REJECTED` to the enum (Postgres native enum — added
  via `ALTER TYPE ... ADD VALUE`, which must run outside a transaction;
  migration 0010 issues `COMMIT` first as the standard workaround).
- `metadata_gen` now advances straight to `PENDING_REVIEW` instead of a
  separate `METADATA_READY` resting state (see ADR 0008 update) — nothing
  automated happens in between, so there's no reason for an extra state
  that itself needs a trigger to move forward.
- New dashboard page `/review`: lists every `PENDING_REVIEW` video with
  its player, thumbnail, title variants, description, tags, and chapters
  — everything a reviewer needs without leaving the page.
- `POST /review/{id}/approve` → `APPROVED`. `POST /review/{id}/reject`
  (requires a `reason` form field) → `REJECTED`, reason recorded in
  `state_transitions.reason`. Plain HTML forms, no JS — a reviewer clicks
  one button.

## Consequences

- `REJECTED` is terminal for now — no automatic rework/regeneration path.
  A human decides what to do with a rejected video (redo the brief,
  regenerate assets, etc.) outside this gate; revisit if volume makes
  that manual step a bottleneck.
- `uploader` (the next unbuilt piece) should only ever pick up
  `APPROVED` videos, never `PENDING_REVIEW` or `REJECTED` directly.
- Postgres enum values can't be removed (`ALTER TYPE ... DROP VALUE`
  doesn't exist) — `REJECTED` is permanent once added, which is fine here
  since it's a real, permanent part of the state machine.
