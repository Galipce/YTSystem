# Spec 0010 — A longer Claude time limit for asset_gen's scene breakdown (mini)

- Status: Shipped
- Mode: lite
- Plan: `specs/plans/0010-plan.md`
- Self-critique: done
- Source: backlog B-19 (spec 0008 pilot, live run 2026-12-08); owner approved the CHANGE lane 2026-12-08
- Design: none (no UI)
- Supersedes: none — spec 0003's limits stay the default (plan 0003, A-1); this adds an opt-in per request

## Intent
asset_gen's scene breakdown is the one Claude request that echoes a whole script back (15–25+ scenes),
and it often needs more than the 120 s every request gets. On 2026-12-08 such runs were killed at
120 s: each killed run still cost one request from the daily allowance of 100, and when both attempts
failed the video waited for the next self-heal tick. With this change that one request may ask for a
longer limit, capped by the service, while every other request keeps today's limits. asset_gen
also builds one video at a time, so two breakdowns never queue behind each other.

## Changed behavior
- [x] CB-1 — `LLMClient.generate_json` accepts an optional time limit in seconds. On
  `TEXT_PROVIDER=claude_code` it is sent to claude_text, which runs the CLI with that limit, capped
  at `CLAUDE_CALL_TIMEOUT_MAX_S` (default 360) and never below 1 s; a run past it is stopped and
  reported as today ("ran past its time limit of <n>s").
- [x] CB-2 — The client waits for such a request as long as its limit plus the same queue margin a
  default request gets (`claude_wait_timeout_s − claude_call_timeout_s`, today 20 s), so a long run
  is not abandoned by its own caller.
- [x] CB-3 — asset_gen's scene breakdown (the first breakdown and the re-source breakdown) asks for
  360 s; no other request in the repo asks for a limit.
- [x] CB-4 — asset_gen's worker runs one job at a time (`max_jobs = 1`); further jobs wait in its
  queue and are claimed in the existing per-channel order.

## Preserved behavior
- [x] PB-1 — A request without a limit runs with `claude_call_timeout_s` (120 s) and the client waits
  `claude_wait_timeout_s` (140 s), exactly as today (plan 0003, A-1: both attempts of a text job fit
  arq's 300 s).
- [x] PB-2 — claude_text still runs one CLI at a time with the concurrency setting at 1 (spec 0003,
  AC-4); each run counts one request against the daily allowance; a caller that disconnects before
  its turn costs no run and no allowance; refusals (allowance, paused, sign-in) are unchanged.
- [x] PB-3 — The other text providers (`anthropic`, `legacy`) accept and ignore the limit; their
  requests are unchanged.
- [x] PB-4 — asset_gen's job timeout (10 800 s), its claim and its output are unchanged.

## Out of scope
- Shrinking the breakdown's answer (not echoing the narration) — a larger asset_gen change.
- Callers of other services waiting behind a long run: a request that gives up while waiting costs no
  allowance (PB-2) and its job is retried; spec 0011 (one video at a time per channel) lowers how
  often two stages wait on each other.
- The daily allowance value (100) and spec 0011's daily production rules.

## Definition of Done
- [x] `scripts/check` green
- [x] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [x] Criterion ↔ evidence table complete for CB-* **and** PB-* (UI: before/after screenshots, agent-captured, judged at SHIP)
- [x] Spec moved to `specs/done/` (immutable there)

## Scorecard (filled at ship)
| Metric | Value |
|---|---|
| Spec revisions | 0 (plan amendment A-1: breakdown stays inline; `test_revisual.py` fake takes the limit) |
| Fix rounds | 1 (fix-1 review r1 L-1, I-2 + deploy-note sentence; one commit of it, `ba7b539`, went in red and was corrected in `8dfccfd`) |
| Review findings: real / noise / deferred | 2 / 1 / 2 (B-20, B-21) |
| Regressions introduced | 0 (one red commit inside the fix round, never pushed to master) |
| Bugs escaped to production | 0 so far |
