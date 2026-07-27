# ADR 0011: platform_watcher AI summarization

**Status:** Accepted
**Date:** 2026-07-27

## Context

`platform_watcher` collected raw RSS entries (YouTube Official Blog,
Creator Insider) with no summarization since M1 (`docs/open-questions.md`
#2 — deferred, no LLM key provisioned at the time). An LLM key has been
available since idea_gen/script_gen shipped, so nothing blocks closing
this gap now.

## Decision

- Every newly-inserted `PolicyUpdate` row (identified via
  `on_conflict_do_nothing(...).returning(...)` — only rows genuinely new
  this pass, keyed on `url`) gets exactly one Claude call
  (`prompts/platform_watcher/v1.md`, same `LLMClient.generate_json`
  adapter as every other service) producing `ai_summary` (2-4 sentences,
  **Turkish** — this bulletin is read directly by the user, not published)
  and `relevance` (`high`/`medium`/`low`, judged specifically against
  whether it could require a change to this pipeline's behavior — e.g. the
  Inauthentic Content Policy or AI-disclosure requirements in CLAUDE.md
  section 2).
- Summarization failures (network, API) are caught and logged; the row
  keeps `ai_summary=NULL` and is simply skipped, never blocking insertion
  of the raw entry itself.
- `report_builder`'s weekly bulletin and the dashboard's `/api/policy-updates`
  now surface `ai_summary`/`relevance` alongside the raw title/link.

## Consequences

- One extra Claude call per newly-collected feed entry (typically a
  handful per week per feed) — negligible cost next to `idea_gen`/`script_gen`.
- `docs/open-questions.md` item 2 is resolved; no other Phase 1 gap
  remains open from that list.
