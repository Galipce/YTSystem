# Spec 0005 — Edit-coherence check on Claude Haiku, after a benchmark

- Status: Shipped
- Mode: lite
- Plan: `specs/plans/0005-plan.md`
- Self-critique: done

## Intent
The quality gate's edit-coherence check — one look per video at a contact sheet of its frames against
their narration — still runs on build.nvidia.com, whose trial terms forbid production use
(`docs/open-questions.md` #9), and in September the free models there judged no better than a coin
flip. ADR 0022 allows moving it to Claude Haiku 5.5 only after a benchmark shows Haiku is reliable;
ADR 0023 puts Claude on the owner's subscription. Success: the check runs on Haiku through the
subscription only once Haiku has passed a measured benchmark built from the owner's own published
videos, the gate is never loosened, and the pipeline's last build.nvidia.com dependency is gone.
Deliberately not done: re-enabling the stock-relevance check (it stays off — ~40 vision calls per
video would exhaust the daily allowance, and search queries fixed stock quality), any change to what
the gate does with a verdict, and re-creating the channels.

## Requirements
1. A vision-provider setting selects the subscription path. With it, the edit-coherence check sends
   its contact sheet and narration to Claude Haiku 5.5 through the `claude_text` service, as one
   request counted against the daily allowance; nothing is sent to build.nvidia.com or the free-model
   proxy, even when their keys are present. The stock-relevance check stays switched off.
2. The check runs on Haiku only when the owner has switched it on AND a benchmark result that passed
   is kept in the repository for the model in use; switching it on without such a result is refused.
   Without one — also after the model changes — the check is skipped and the video carries a visible
   note that the coherence check was not run; it still goes to human review, never straight to upload.
3. The benchmark is built from the owner's own published videos on the channels given to it (first
   run: Mind Patterns only): frames and their auto-captions are fetched without spending YouTube API
   quota; videos without auto-captions are skipped. It holds 20 cases — 10 where a video's frames are
   paired with its own narration (should pass) and 10 where they are paired with the narration of
   another video of the same channel (should fail). The labels come from that pairing, not from a
   person. Each case shows Haiku what the real check shows: one contact sheet of 6 frames with the
   caption lines spoken at those moments.
4. Haiku passes the benchmark when it answers at least 85% of the cases correctly AND at least 80% of
   the matching cases with "passes" AND at least 80% of the mismatched cases with "fails". The result
   — per case and in total, with the model id and date — is kept in the repository.
5. What the gate does with a verdict is unchanged: a failed check still sends the video back for new
   visuals up to the existing limit, then to human review with the warning; a passed check lets it
   continue. The gate is never loosened to make Haiku pass.
6. When the subscription refuses at run time (usage-limit pause, daily allowance used up, sign-in
   failure) or the check cannot get a usable answer after its retries, the check is skipped as today
   (fail-open) with the reason in the video's note; the video still goes to human review.
7. The benchmark run costs at most 40 requests and fits inside one day's allowance.

## User experience
- Flow (owner, once): run the benchmark command on the server → it fetches the cases, asks Haiku,
  prints the score per direction and the verdict, and writes the result file → if it passed, the check
  is switched on for that model.
- States: passed (check may be switched on); failed (check stays off, the score shows why); could not
  build 20 cases (says how many usable videos it found, writes no result); subscription refused (says
  so, writes no result).
- Design reference: none — the flow above is the design (command line).
- Accessibility: plain text output.

## Constraints & out of scope
- Sensitive area: Policy guardrails & quality gates (`docs/domain.md`).
- Out of scope: the stock-relevance check (stays off); the VidPulse score and other gates; re-creating
  channels; any API-key path for vision.
- Owner decisions S1–S7 (clarify, 2026-12-07) folded in: subscription path, relevance check off,
  benchmark from own videos with automatic labels, the 85% / 80% / 80% bar, check off if Haiku fails,
  fail-open at run time, ≤ 40 requests.
- Self-critique G1–G7 folded in (channels as input, Mind Patterns first; the real check's input shape;
  same-channel mismatches; result kept in the repo and required to switch on; caption-less videos
  skipped; result tied to the model id). Spec approved by Galip Badem, 2026-12-07.
- Open technical risk for PLAN: whether the Claude Code CLI accepts an image in print mode (G7); if
  not, back to ANALYZE (R-08).

## Acceptance criteria
- [x] AC-1 — With the subscription vision setting and NVIDIA and proxy keys present, a coherence check
  sends exactly one request with the contact sheet to `claude_text`, it is counted, and nothing reaches
  build.nvidia.com or the proxy.
- [x] AC-2 — With no passed benchmark kept for the configured model (none, a failed one, or one for
  another model), switching the check on is refused / the check is not run, the video's note says so,
  and the video still reaches human review.
- [x] AC-3 — The benchmark command builds 10 matching and 10 same-channel mismatched cases (6-frame
  contact sheet + caption lines each) from the given channel's videos without calling the YouTube Data
  API, skips videos without captions, and refuses to score with fewer than 20 cases.
- [x] AC-4 — The verdict follows the bar exactly: 17/20 with ≥ 8/10 on each side passes; 17/20 with
  7/10 on one side fails; 16/20 fails; a model answering "fails" to everything fails.
- [x] AC-5 — The result file holds every case's answer, the totals, the model id and the date.
- [x] AC-6 — A failed verdict sends the video back for new visuals, and after the existing limit to
  human review with the warning; a passed verdict lets it continue — identical to today's handling.
- [x] AC-7 — A usage-limit pause, a used-up allowance, a sign-in failure or three unusable answers
  skip the check with the reason in the note, and the video still reaches human review.
- [x] AC-8 — The benchmark run makes at most 40 requests.
- [x] AC-9 — Live: the benchmark has run once on the home server and its result is recorded; the
  check is switched on only if it passed.

## Definition of Done
- [x] Every acceptance criterion mapped to proof (test or reproducible observation)
- [x] `scripts/check` green
- [x] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [x] Docs / ADRs updated if behavior or architecture changed
- [x] Spec moved to `specs/done/` (it becomes immutable there)

## Scorecard (fill at ship — honest numbers make the process improvable)
| Metric | Value |
|---|---|
| Spec revisions | 1 (self-critique fold-in) |
| Fix rounds | 2 (fix-1 review r1, fix-2 review r2) |
| Review findings: real / noise / deferred | 13 / 3 / 1 (B-14, proposed) |
| Regressions introduced | 0 |
| Bugs escaped to production | 0 so far (pipeline not running; benchmark FAILED 11/20, check stays off) |
