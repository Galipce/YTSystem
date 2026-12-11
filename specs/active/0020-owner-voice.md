# Spec 0020 — Mind Patterns narrated in the owner's cloned voice

- Status: Draft
- Mode: lite
- Plan: `specs/plans/0020-plan.md`
- Self-critique: pending (after 0019 ships)

## Intent
Split from spec 0019 (channel separation, owner 2026-12-11) and backlog B-12. Both channels narrate
in stock Kokoro voices today; a stock synthetic voice is part of what makes a faceless channel read
as mass-produced. The owner will not record narration, but agrees to Mind Patterns being narrated in
a clone of the owner's own voice. Success: after a desk test the owner picked a cloning model that
is free, runs on the home server without a GPU and whose licence allows a monetized channel, and new
Mind Patterns videos are narrated in that voice while Delta Ledger keeps its own. Not done here: any
other channel in the cloned voice, live recording, or a paid voice service.

## Requirements
1. **A desk test first.** Before Mind Patterns changes voice, two or three voice-cloning models are
   tried on the home server: each one's licence must allow narration on a monetized YouTube channel,
   it must run without a GPU and without any paid or outside service, and it narrates the same
   passage from the owner's 1-2 minute recording. The owner listens to the samples and picks one, or
   none. The result — models, licences, narration time, the owner's choice — is written down.
2. **Mind Patterns only.** New Mind Patterns videos are narrated in the owner's cloned voice; Delta
   Ledger keeps its own stock voice (am_michael); no two channels ever share a narration voice. If
   the owner picks no model, Mind Patterns keeps today's voice and this spec closes with the test.
3. **When the cloned voice fails.** The video fails with a named reason and is replaced as any
   failed video is (spec 0011), and the owner gets one Telegram message — never a silent switch to
   a stock voice.
4. **The owner's recording stays private.** The recording and anything derived from it (a voice
   profile or model) are personal data: they never enter the repository (which is public), are never
   sent to an outside service, and live only on the home server.

## User experience
none — no user interface. The owner provides one recording and listens to desk-test samples (files
on the server).

## Constraints & out of scope
- Zero cost; no outside service. Every upload still declares altered or synthetic content (spec
  0006) — a cloned voice is synthetic.
- The home server has no GPU (Ryzen 3 3200U, 5.2 GB RAM): narration of a 5-minute Mind Patterns
  script must finish within 45 minutes; a slower model fails the desk test.
- A model whose weights forbid commercial use (e.g. XTTS-v2, F5-TTS weights) is never a candidate.
- Out of scope: Delta Ledger's voice; live recording; a paid voice service; re-narrating anything
  already made.

## Acceptance criteria
- [ ] AC-1 — The desk-test record names at least two candidate models, each with its licence and why
  it allows a monetized channel, its narration time on the home server for the same passage, and the
  owner's choice (a model or none). (observation)
- [ ] AC-2 — After the deploy, a new Mind Patterns video is narrated in the owner's cloned voice and
  a new Delta Ledger video in its own, different voice; channel setup refuses a configuration where
  two channels share a voice.
- [ ] AC-3 — When cloned-voice narration fails, the video fails with a named reason, is replaced per
  spec 0011 and one Telegram message is sent; no Mind Patterns video is narrated in another voice.
- [ ] AC-4 — No file in the repository holds the owner's recording or anything derived from it, and
  narration in the cloned voice makes no request outside the home server.
- [ ] AC-5 — Narrating a 5-minute Mind Patterns script in the cloned voice on the home server takes
  at most 45 minutes.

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
