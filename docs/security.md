# Security

> Filled at bootstrap (2026-12-06). Baseline rules agents must honor in every plan and review.

## Secrets
- Secrets never enter the repo, specs, prompts, or chat. `.env` is gitignored; `.env.example`
  lists every variable (empty values) and is updated in the same commit that adds one.
- Agents never print secret values, even when debugging (`wc -l .env` is fine; `cat .env` is not).
- Per-channel YouTube credentials live in the `channels` table. **Gap (2026-12-06):** they are
  stored as plain text, although the original constitution required encryption at rest — backlog B-3.

## Input & output
- Model output is untrusted input: parsed leniently, then validated against its schema before use
  (`docs/conventions.md`, Error handling). It is never executed or used to build shell commands.
- ffmpeg/ffprobe are called with argument lists, never through a shell string with interpolated text.
- Dashboard uploads (`/vidpulse`) are checked for type and size before being stored or forwarded.
- Error messages and alerts never contain secrets, tokens or full request headers.

## AuthN / AuthZ
- Single operator (the channel owner). Target: every dashboard route that changes state (review
  approve/reject, manual upload, VidPulse upload) is behind authentication; read-only pages may be too.
- **Gap (2026-12-06):** the dashboard has no authentication at all — backlog B-2, high priority.
  Zero-cost fix: HTTP Basic auth in the app or the reverse proxy's basic-auth middleware.
- YouTube OAuth scopes are the minimum the services use (upload, read analytics).

## Dependencies
- New dependencies must be open source with a license that allows commercial use, free of charge,
  pinned at least to `x.y.*`, and justified in the PR (what it replaces, why not stdlib/existing).
- A paid SaaS SDK or API needs a cost ADR first (`docs/domain.md`, Cost principle).
- Prefer packages already in the image; every extra heavy dependency slows every check run.

## Review lens
Security is a mandatory dimension of every independent review (see `prompts/review.md`), not a
separate afterthought phase. Changes in a sensitive area (`docs/domain.md`) get the extra checks
listed there.
