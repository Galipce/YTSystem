# Spec 0007 — Re-create the channels on the home server

- Status: Shipped
- Mode: lite
- Plan: `specs/plans/0007-plan.md`
- Self-critique: done

## Intent
The VPS and its database are gone (2026-12-07); the YouTube channels themselves still exist with
their published videos. The owner wants Mind Patterns producing again on the home server: its row
re-created with its own YouTube access, that access lasting without a weekly re-consent, and its
already-published videos known to the system so new ideas do not repeat them. Success: Mind Patterns
is set up and verified against YouTube, and a first pilot video reaches human review on the home
server. Delta Ledger is created ready but closed until its own YouTube channel and its own Google
Cloud OAuth client exist. Deliberately not done: encrypting the stored credentials (B-3 stays),
uploading the pilot (the owner's call after review), the AI-series channel.

## Requirements
1. Setup creates or updates each channel by its slug and is safe to re-run. Mind Patterns gets its
   name, niche, category, accent colour, script length targets and its Kokoro voice; no setting from
   the retired voice provider is left on it. Delta Ledger is created with its own settings and stays
   closed (placeholder) with no YouTube access.
2. Each channel's YouTube access comes from that channel's own keys on the server, never from a
   shared set: Mind Patterns' setup refuses when its keys are missing, and refuses when they equal
   another channel's keys. Delta Ledger's keys, once present, are picked up by the same setup run and
   only then may it leave placeholder.
3. Setup leaves Mind Patterns paused. The owner un-pauses it with an explicit activate option of the
   same setup command, which is refused unless that run's verification succeeded (the dashboard has
   no pause control — found at PLAN, 2026-12-07); nothing is produced for a paused channel
   (unchanged behaviour).
4. Setup verifies each channel's YouTube access with one read-only call that costs the least quota,
   and reports the channel's title and handle it reached; a refused or expired access is reported as
   such and the channel stays paused.
5. The YouTube access does not expire after 7 days: the OAuth consent screen is set to "In production"
   (unverified, personal use). The written rule BR-5 changes accordingly; the weekly re-consent note
   goes away. The daily refresh-token check still alerts if access is ever revoked; its alert text
   no longer says the consent screen is in Testing.
6. The OAuth consent itself runs on the owner's computer in a browser, with the existing token tool
   run in a container; the resulting values are typed into the server's `.env` by the owner. No
   credential value appears in chat, specs, logs, commit history or the setup's own output (set /
   missing only).
7. A channel's already-published videos are imported — YouTube id, title and publish date — from the
   channel's public page without spending YouTube Data API quota. Re-running adds only new ones.
   Idea generation then sees these titles among the channel's past videos and does not propose a
   repeat of them. Imported videos never enter production, review or upload.
8. Live: on the home server Mind Patterns is set up and verified (requirement 4) and, after the owner
   un-pauses it, one pilot video goes through the pipeline to human review.

## User experience
none — no user interface beyond the existing dashboard (review). Owner flow, once per
channel: create a "Desktop app" OAuth client in the channel's own Google Cloud project with the
consent screen "In production" → run the token tool on own computer and consent in the browser →
type the values into the server's `.env` → run setup → read its report (set / missing, verified
title and handle, videos imported) → run setup with the activate option.
States of the setup report: keys missing (refused, nothing written for that channel); keys shared
with another channel (refused); access refused / expired (written, stays paused, says why); verified
(written, paused, title + handle shown); import found N new videos / none new.

## Constraints & out of scope
- Sensitive areas: secrets (`docs/security.md`), policy guardrails (BR-5) (`docs/domain.md`).
- Out of scope: encrypting stored credentials (B-3); uploading the pilot; Delta Ledger's YouTube
  channel and branding (`docs/youtube-channel-setup-delta-ledger.md`, owner's manual steps); the
  AI-series channel; analytics history of the old videos.
- BR-5's text also says uploads are `unlisted` while the uploader sends `private` + a scheduled
  publish time (pinned in spec 0006); BR-5 is rewritten to match the code in the same change.
- Owner decisions (clarify, 2026-12-07, "önerilerle devam"): Mind Patterns first, Delta Ledger
  closed until its channel and client exist; consent screen "In production"; credentials via the
  owner's browser + server `.env`, per-channel keys; B-3 stays deferred, revisited before the first
  real upload; import published videos via the public page (id, title, date).
- Self-critique folded in: setup refuses shared keys (separate client per channel,
  `docs/youtube-channel-setup-delta-ledger.md` step 9; quota is per Google Cloud project); verify call
  is read-only and minimal; imported videos are excluded from every production stage; a failed
  verification never leaves the channel un-paused.

## Acceptance criteria
- [x] AC-1 — Running setup twice on an empty database yields exactly one Mind Patterns and one Delta
  Ledger row with the specified settings; Mind Patterns carries its Kokoro voice and paused status;
  Delta Ledger is placeholder with no YouTube access.
- [x] AC-2 — With Mind Patterns' keys missing, setup refuses for it and writes nothing for it; with
  its keys equal to Delta Ledger's, setup refuses both.
- [x] AC-3 — Setup output and logs show only "set" / "missing" for every credential, never a value
  (checked with known fake values).
- [x] AC-4 — Verification makes one read-only YouTube call per channel and reports title and handle;
  a refused access is reported and the channel stays paused; the activate option un-pauses only
  after a successful verification in the same run, and is refused otherwise.
- [x] AC-5 — Import adds the channel's published videos (id, title, date) without any YouTube Data
  API call; a second run adds none; an imported video is never picked up by any production stage,
  review or upload.
- [x] AC-6 — Idea generation's past-video context for the channel includes imported titles.
- [x] AC-7 — `docs/domain.md` BR-5 states "In production" consent and the actual upload privacy;
  the channel-setup docs tell the owner the consent-screen step and the token-tool container run.
- [x] AC-8 — Live: on the home server Mind Patterns is verified and its published videos are
  imported (split at ship, 2026-12-08: 64 imported, channel id `UC8XXdy9yjD9D41shuDTrhPQ`; evidence in
  the plan).
- [ ] ~~AC-9 — Live: after the owner un-pauses Mind Patterns, one pilot video reaches human
  review.~~ → moved to spec 0008 — Galip Badem, 2026-12-08, the owner asked for a full metadata
  validation and channel audit before any production; the pilot is that spec's last step.

## Definition of Done
- [x] Every acceptance criterion mapped to proof (test or reproducible observation)
- [x] `scripts/check` green
- [x] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [x] Docs / ADRs updated if behavior or architecture changed
- [x] Spec moved to `specs/done/` (it becomes immutable there)

## Scorecard (fill at ship — honest numbers make the process improvable)
| Metric | Value |
|---|---|
| Spec revisions | 2 (activate option at PLAN — no dashboard pause control; AC-8 split at ship, pilot moved to 0008) |
| Fix rounds | 3 (fix-1 review r1; fix-2 review r2, test only; fix-3 VERIFY r1, test + docs) |
| Review findings: real / noise / deferred | 10 / 4 / 0 (+ VERIFY: 2 real, 1 noise) |
| Regressions introduced | 0 |
| Bugs escaped to production | 0 so far (setup + import ran live; pipeline not started) |
