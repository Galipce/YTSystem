# Spec 0002 — Text generation on Claude Haiku 5.5 with a monthly spend cap

- Status: In progress
- Mode: lite
- Plan: `specs/plans/0002-plan.md`
- Self-critique: done

## Intent
The channel owner cannot earn with content generated on build.nvidia.com trial keys, whose terms
forbid production use (`docs/open-questions.md` #9). ADR 0022 moves production text generation
(scripts, metadata, translations, summaries) to Claude Haiku 5.5 on prepaid Anthropic credit, with a
hard $15/month ceiling the owner never has to watch by hand. Success: every text request in
production goes to Claude, the month's spend is known at any moment, the owner hears about it on
Telegram before the ceiling, and the system stops asking for more text instead of failing noisily
once the ceiling is reached. Voice (spec 0003) and the image relevance / coherence checks (spec 0004)
are deliberately not part of this spec; the channels stay paused until all three ship.

## Requirements
1. In production configuration every text generation request is answered by Claude Haiku 5.5. No
   text request is sent to build.nvidia.com or to the free-model proxy, even if their keys are
   still present in the environment.
2. Structured (JSON) text tasks ask the model for low reasoning effort; script writing (`script_gen`
   only) asks for medium effort (script quality is what the viewer sees).
3. Every answered request adds its cost, computed from the reported token usage at Haiku 5.5 list
   prices (higher price tier when the prompt exceeds 100K tokens), to the current month's spend —
   including answers our parser later rejects, and including thinking tokens (billed as output).
   Cached prompt tokens, if any, are counted at the full input price, so the total never
   under-states spend. The month is the UTC calendar month. The running total survives restarts
   and is shared by every environment pointed at the same database.
4. The monthly ceiling is a setting, default $15.
5. When a request pushes the month's spend to 70% of the ceiling or more, the owner gets one
   Telegram alert for that month — not one per request, also when several workers cross it at
   the same moment. If Telegram cannot be reached, generation continues and the alert is tried
   again on the next request (it counts as sent only once delivered).
6. When the month's spend has reached the ceiling, new text requests are refused before anything
   is sent to Anthropic, with an error that names the ceiling; the owner gets one Telegram alert
   for that month. Work resumes automatically when the month changes or the ceiling is raised.
   Requests already in flight when the ceiling is reached are allowed to finish, so the total may
   exceed the ceiling by at most what those requests cost (accepted overshoot).
7. Errors from Anthropic that cannot succeed on retry (no credit, bad key, invalid request) fail the
   job at once with a clear message — no retry loop and no switch to another provider. Temporary
   errors (rate limit, overload) are retried as today.
8. If the Anthropic key is missing, text generation fails with a message that says so; it never
   falls back to another provider silently.

## User experience
none — no user interface (Telegram alerts are text messages; their wording is set in the plan).

## Constraints & out of scope
- Out of scope: Kokoro TTS (spec 0003); vision relevance / coherence checks (spec 0004, sensitive
  area — quality gates); Anthropic account settings (prepaid credit, auto-reload off) — owner does
  these by hand in the Console; reconciliation against Anthropic's usage API; Sonnet for scripts;
  home Linux server setup (`docs/open-questions.md` #10); VidPulse's own model calls.
- The spend total is our own estimate from token usage; Anthropic's prepaid balance remains the
  physical limit.
- Split: 0002 text + spend cap → 0003 Kokoro TTS → 0004 vision on Haiku after benchmark —
  accepted by Galip Badem, 2026-12-07.

## Acceptance criteria
- [ ] AC-1 — With production settings and an NVIDIA key also present, a script, metadata and
  translation request each reach Anthropic with model `claude-haiku-5-5`; none reaches
  build.nvidia.com or the proxy.
- [ ] AC-2 — JSON task requests carry low effort; the script request carries medium effort.
- [ ] AC-3 — An answered request with known usage adds exactly its computed cost to the month's
  total (both price tiers covered: ≤ 100K and > 100K prompt tokens; thinking tokens counted as
  output; an answer the parser rejects is still counted), and the total is still there
  after a restart.
- [ ] AC-4 — Crossing 70% of the ceiling sends exactly one Telegram alert in that month, even after
  further requests and when two requests cross it concurrently; if the first send fails, the next
  request sends it.
- [ ] AC-5 — With the month's total at or above the ceiling, a new request is refused without
  contacting Anthropic, the error names the ceiling, and exactly one ceiling alert is sent that month.
- [ ] AC-6 — In a new UTC month the total starts at zero and both alerts can fire again; raising
  the ceiling setting lets requests through again in the same month.
- [ ] AC-7 — A "credit balance too low" / authentication / invalid-request error fails the job on
  the first attempt with a clear message and no other provider is tried; a rate-limit or overload
  error is retried.
- [ ] AC-8 — With no Anthropic key, a text request fails with a message naming the missing key and
  nothing is sent anywhere.

## Definition of Done
- [ ] Every acceptance criterion mapped to proof (test or reproducible observation)
- [ ] `scripts/check` green
- [ ] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [ ] Docs / ADRs updated if behavior or architecture changed
- [ ] Spec moved to `specs/done/` (it becomes immutable there)

## Scorecard (fill at ship — honest numbers make the process improvable)
| Metric | Value |
|---|---|
| Spec revisions | |
| Fix rounds | |
| Review findings: real / noise / deferred | |
| Regressions introduced | |
| Bugs escaped to production | |
