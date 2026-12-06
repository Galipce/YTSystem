# Backlog — deferred findings

Findings a human triaged as **defer**: real, but fixed later by decision (`workflows/feature-development.md`,
step 7). Nothing lands here without that decision; noise is rejected in the triage record, not parked here.

- A criterion moved out at the ship gate (R-08, `→ moved to B-<n>`) lands here too, by the
  human's ship decision; the entry names the spec and criterion.
- One entry per finding, newest last. Delete the entry in the commit of the work that closes it.
- An entry that grows into new behavior becomes a spec (`specs/active/`), not a fix.

<!-- Format (labels stay English):
- **B-<n>** — <finding, one line> — Source: spec <NNNN>, review round <n> (<file:line>) — Severity: <…>
  — Recommendation: <the reviewer's action> — Deferred by: <name>, <YYYY-MM-DD>, <why>
  A decision deferred at bootstrap (its REPORT) uses Source: bootstrap <YYYY-MM-DD>.
-->

- **B-2** — The dashboard has no authentication; review approve/reject, manual upload and VidPulse upload are open to anyone who reaches it — Source: bootstrap 2026-12-06 (`dashboard/app/main.py`) — Severity: high — Recommendation: HTTP Basic auth (zero cost) on every state-changing route — Deferred by: Galip Badem, 2026-12-06, needs a spec
- **B-3** — YouTube client secrets and refresh tokens are stored in plain text in `channels` (`shared/models.py:50-51`), against the original "encrypted at rest" rule — Source: bootstrap 2026-12-06 — Severity: medium — Recommendation: Fernet encryption with the key in `.env` (`cryptography`, free) — Deferred by: Galip Badem, 2026-12-06, needs a spec
- **B-4** — Forbidden-dependency exception: `dashboard/app/main.py:15` imports `services.uploader.generator` — Source: bootstrap 2026-12-06 — Severity: low — Recommendation: enqueue on the uploader's queue instead (`/refactor`) — Deferred by: Galip Badem, 2026-12-06, behavior-preserving change, not bootstrap work
- **B-5** — No linter/formatter — Source: bootstrap 2026-12-06 — Severity: low — Recommendation: add `ruff` as a `[fast]` check step with a baseline config, fix findings in its own spec — Deferred by: Galip Badem, 2026-12-06, would turn check red on day one
- **B-6** — 12 tests skip without a real Postgres/redis/network; no integration step — Source: bootstrap 2026-12-06 (`docs/testing.md`) — Severity: medium — Recommendation: full-only `integration` step with throwaway postgres+redis containers (own compose project, `down -v` in the same step), `alembic upgrade head` first — Deferred by: Galip Badem, 2026-12-06, needs migrations/seed work
- **B-7** — Forbidden dependencies FD-1…FD-3 are documented, not tested — Source: bootstrap 2026-12-06 (`docs/architecture.md`) — Severity: low — Recommendation: an import-scan test (ast) with B-4's exception listed until it is removed — Deferred by: Galip Badem, 2026-12-06, new test = new work
- **B-8** — Stale docs: `docs/current-state.md` stops at 2026-07/08 (no `channels` table, Delta Ledger, NVIDIA/free-model switch, Shorts); `config/channels/*/models.yaml` still name Claude Opus / ElevenLabs as primary — Source: bootstrap 2026-12-06 — Severity: medium (agents plan from it) — Recommendation: refresh both from code + the live VPS state — Deferred by: Galip Badem, 2026-12-06, needs live channel status from the VPS
- **B-9** — Thumbnail text that does not fit even as two lines at MIN_FONT_SIZE (one word over ~33 capitals, or ~60+ capitals in all) still reaches YouTube's duration-badge corner — Source: fix B-1, review round 1 (L-1, `services/thumbnail_gen/generator.py` `_layout_text`) — Severity: low — Recommendation: after layout, truncate with an ellipsis or cap the box width; or enforce BR-13's ≤ 3 words when validating thumbnail_text — Deferred by: Galip Badem, 2026-12-06, not a regression; the schema asks for 2-4 words
- **B-10** — `tests/test_requirements_pinned.py` accepts `>=` and major-only pins (`pydantic==2.*`, `pillow==11.*`, `yt-dlp>=2026.7.4`), looser than docs/security.md's `x.y.*` — Source: fix B-1, review round 1 (L-3) — Severity: low — Recommendation: tighten the guard to `==x.y.*`, with yt-dlp as a named exception (it must track upstream) — Deferred by: Galip Badem, 2026-12-06, B-1 only had to catch missing versions
