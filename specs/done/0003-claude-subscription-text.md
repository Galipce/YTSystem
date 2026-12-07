# Spec 0003 — Text generation on the owner's Claude subscription

- Status: Shipped
- Mode: lite
- Plan: `specs/plans/0003-plan.md`
- Self-critique: done

## Intent
The owner already pays for a Claude subscription and does not want to pay for the Anthropic API as
well (ADR 0023). Production text — scripts, metadata, translations, summaries — should therefore be
written by Claude through the owner's subscription, on the owner's home server, for the owner's own
channels only. Success: every production text request is answered through the subscription at no
extra cost, the pipeline stays well inside "ordinary, individual usage", the owner hears on Telegram
before the pipeline's daily allowance runs out, and when the subscription's usage limit is hit the
pipeline waits for the reset instead of hammering it. Not done here: voice (Kokoro), the vision
benchmark, and removing the API path of spec 0002 — it stays available but switched off.

## Requirements
1. A text-provider setting value selects the subscription path. With it, every text generation
   request is answered by Claude Haiku 5.5 through the unmodified Claude Code command-line tool
   signed in with the owner's long-lived subscription token. No text request goes to the Anthropic
   API, build.nvidia.com or the free-model proxy, even when their keys are present.
2. On this path the service refuses to start when an Anthropic API key is present in its
   environment (the tool would bill the API instead of the subscription), and a text request fails
   with a message naming the missing token when the subscription token is absent. Neither case
   falls back to another provider.
3. Structured (JSON) tasks get an answer that our parser accepts or the request fails as today
   (two attempts in total); script writing keeps its own task as today. As in spec 0002, JSON
   tasks ask for low reasoning effort and script writing for medium (less subscription quota).
4. At most a set number of text requests run at the same time across the whole system (setting,
   default 1); further requests wait their turn for as long as their job may run, then fail as a
   temporary error and are retried like one.
5. There is a daily request allowance (setting, default 100 requests per UTC day), counted across
   all services (the dashboard's VidPulse call included) and surviving restarts. Every attempt
   handed to the tool counts, retries included, answered or not.
   At 80% of the allowance the owner gets one Telegram alert that day; once it is used up, new text
   requests are refused before the tool is started, with an error naming the allowance, and the
   owner gets one alert that day. Work resumes on the next UTC day or when the allowance is raised.
   An alert that cannot be delivered is tried again on the next request.
6. When the tool reports that the subscription's usage limit is reached, the request fails at once
   (no retry), the owner gets one Telegram alert naming the reset time when the tool reports one,
   and every text request until that time is refused without starting the tool. If no reset time
   is reported, text requests are refused for one hour, then tried again.
7. A single call that runs past its time limit (set in the plan) is stopped and treated as a
   temporary failure. A failed sign-in (expired or revoked token) fails the job at once with a message telling the
   owner to renew the token; no retry. Temporary failures (the tool crashes, times out, or reports
   an overload) are retried as today.
8. Spec 0002's monthly dollar ledger and its alerts are not used on this path; switching the
   setting back to the API path restores spec 0002's behavior unchanged.

## User experience
none — no user interface (Telegram alerts are text messages; their wording is set in the plan).

## Constraints & out of scope
- Terms (ADR 0023): the tool is called as shipped — never in its "bare" mode, never through the
  Agent SDK; requests are only for the owner's own channels.
- Out of scope: installing the tool and the token on the server (owner + deploy note); Kokoro TTS;
  the vision benchmark; VidPulse's own model calls; measuring the subscription's remaining quota
  (Anthropic gives no API for it).
- The spec numbers in `docs/roadmap.md` and ADR 0022 (0003 Kokoro, 0004 vision) move up by one.
- Self-critique G1–G8 folded in as recommended; spec approved by Galip Badem, 2026-12-07. The owner
  is open to better alternatives proposed in PLAN (defaults, thresholds), each as a proposal.
- Amended at plan approval (plan 0003 R-1, R-08): effort low for JSON / medium for scripts instead
  of the tool default — Galip Badem, 2026-12-07.

## Acceptance criteria
- [x] AC-1 — With the subscription setting and API, NVIDIA and proxy keys all present in a test
  environment, a script, metadata and translation request each start the tool with model Haiku
  5.5 and the subscription token (medium effort for the script, low for the others); nothing
  reaches the API, build.nvidia.com or the proxy.
- [x] AC-2 — On the subscription path, an environment with an Anthropic API key fails at startup
  with a message naming that key; with no subscription token, a text request fails naming the
  token and the tool is never started.
- [x] AC-3 — A JSON task whose first answer does not parse is asked a second time; two unparsable
  answers fail the job; a parsable answer is returned as the task's data.
- [x] AC-4 — With the concurrency setting at 1, two simultaneous requests never run the tool at the
  same time.
- [x] AC-5 — Requests up to the allowance pass; the request that reaches 80% triggers exactly one
  alert that day, also when two requests cross it together; a failed alert is sent by the next
  request; at the allowance a new request is refused naming the allowance without starting the
  tool, with exactly one alert that day; the count survives a restart.
- [x] AC-6 — On the next UTC day, and after the allowance is raised, requests pass again and the
  alerts can fire again.
- [x] AC-7 — A usage-limit answer from the tool fails the job on the first attempt, sends one alert
  with the reported reset time, and refuses later requests without starting the tool until that
  time; after it, requests pass. With no reset time reported, requests are refused for one hour.
- [x] AC-8 — A sign-in failure fails on the first attempt with a renew-the-token message; a crash,
  timeout or overload answer is retried.
- [x] AC-9 — Switching the setting back to the API path leaves spec 0002's tests green and the
  monthly ledger in use; on the subscription path the monthly ledger is never written.

## Definition of Done
- [x] Every acceptance criterion mapped to proof (test or reproducible observation)
- [x] `scripts/check` green
- [x] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [x] Docs / ADRs updated if behavior or architecture changed
- [x] Spec moved to `specs/done/` (it becomes immutable there)

## Scorecard (fill at ship — honest numbers make the process improvable)
| Metric | Value |
|---|---|
| Spec revisions | 2 (self-critique fold-in; effort amendment at plan approval) |
| Fix rounds | 3 (fix-1 review r1, fix-2 review r2, fix-3 verify) |
| Review findings: real / noise / deferred | 9 / 2 / 1 (B-11) |
| Regressions introduced | 0 |
| Bugs escaped to production | 0 so far (not deployed) |
