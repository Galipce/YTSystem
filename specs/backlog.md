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

- **B-3** — YouTube client secrets and refresh tokens are stored in plain text in `channels` (`shared/models.py:50-51`), against the original "encrypted at rest" rule — Source: bootstrap 2026-12-06 — Severity: medium — Recommendation: Fernet encryption with the key in `.env` (`cryptography`, free) — Deferred by: Galip Badem, 2026-12-06, needs a spec
- **B-4** — Forbidden-dependency exception: `dashboard/app/main.py:15` imports `services.uploader.generator` — Source: bootstrap 2026-12-06 — Severity: low — Recommendation: enqueue on the uploader's queue instead (`/refactor`) — Deferred by: Galip Badem, 2026-12-06, behavior-preserving change, not bootstrap work
- **B-5** — No linter/formatter — Source: bootstrap 2026-12-06 — Severity: low — Recommendation: add `ruff` as a `[fast]` check step with a baseline config, fix findings in its own spec — Deferred by: Galip Badem, 2026-12-06, would turn check red on day one
- **B-6** — 12 tests skip without a real Postgres/redis/network; no integration step — Source: bootstrap 2026-12-06 (`docs/testing.md`) — Severity: medium — Recommendation: full-only `integration` step with throwaway postgres+redis containers (own compose project, `down -v` in the same step), `alembic upgrade head` first — Deferred by: Galip Badem, 2026-12-06, needs migrations/seed work
- **B-7** — Forbidden dependencies FD-1…FD-3 are documented, not tested — Source: bootstrap 2026-12-06 (`docs/architecture.md`) — Severity: low — Recommendation: an import-scan test (ast) with B-4's exception listed until it is removed — Deferred by: Galip Badem, 2026-12-06, new test = new work
- **B-9** — Thumbnail text that does not fit even as two lines at MIN_FONT_SIZE (one word over ~33 capitals, or ~60+ capitals in all) still reaches YouTube's duration-badge corner — Source: fix B-1, review round 1 (L-1, `services/thumbnail_gen/generator.py` `_layout_text`) — Severity: low — Recommendation: after layout, truncate with an ellipsis or cap the box width; or enforce BR-13's ≤ 3 words when validating thumbnail_text — Deferred by: Galip Badem, 2026-12-06, not a regression; the schema asks for 2-4 words
- **B-10** — `tests/test_requirements_pinned.py` accepts `>=` and major-only pins (`pydantic==2.*`, `pillow==11.*`, `yt-dlp>=2026.7.4`), looser than docs/security.md's `x.y.*` — Source: fix B-1, review round 1 (L-3) — Severity: low — Recommendation: tighten the guard to `==x.y.*`, with yt-dlp as a named exception (it must track upstream) — Deferred by: Galip Badem, 2026-12-06, B-1 only had to catch missing versions
- **B-11** — With `CLAUDE_MAX_CONCURRENT` > 1, two runs hitting the usage limit together each send a pause alert, and `ensure_open` + `count` being two statements lets the daily allowance overshoot by up to N-1 — Source: spec 0003, review round 1 (L-2) — Severity: low — Recommendation: reset the pause alert only when the new `until` is later; make the count conditional (`… SET requests = requests + 1 WHERE requests < :cap RETURNING`) — Deferred by: Galip Badem, 2026-12-07, default is 1 and the setting is documented to stay 1
- **B-12** — Narrate the channels in the owner's own cloned voice instead of a stock Kokoro voice — Source: owner, 2026-12-07 (during spec 0004) — Severity: low — Recommendation: desk test first: confirm 2–3 cloning models whose licence allows a monetised channel (candidates Chatterbox, OpenVoice v2; not XTTS-v2 or F5-TTS weights, non-commercial), one 1–2 min clean recording from the owner, a sample and a timed run per model on the home server (no GPU), owner compares with Kokoro; then its own spec behind the same narration contract — Deferred by: Galip Badem, 2026-12-07, last in the queue
- **B-13** — No test fails if `metadata_gen` stops setting `contains_synthetic_media = True` (BR-6, a YouTube policy guardrail); `tests/test_uploader.py` builds its video with the flag already set — Source: spec 0004, VERIFY round 1 (gap 2, mutation M13 survived the full suite) — Severity: medium — Recommendation: a metadata_gen test asserting the flag is True after a run, for every provider; do it before the channels are re-created — Deferred by: Galip Badem, 2026-12-07, behaviour older than spec 0004 and outside its file list
