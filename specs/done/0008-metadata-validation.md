# Spec 0008 — Metadata validation, channel audit, then the pilot

- Status: Shipped
- Mode: lite
- Plan: `specs/plans/0008-plan.md`
- Self-critique: done

## Intent
The pipeline is about to produce again for Mind Patterns (spec 0007), and the owner wants nothing to
reach review or YouTube with a title, description or tags that YouTube would reject or that break the
channel's own rules. Today YouTube's hard limits are not checked anywhere — a violation surfaces only
as a failed upload after the owner has already approved the video — and the channel's rules (title
length, variants, tag count, keyword placement, hashtags) live only in the prompt. The owner also
wants the channel's settings on YouTube audited against a checklist before production. Success:
invalid metadata never reaches YouTube, every rule break is visible at review, the channel audit
lists what is right and what needs the owner's hand, and one pilot video reaches review. Deliberately
not done: changing how titles are written (SEO / CTR strategy — that comes from report reviews),
changing any channel setting automatically.

## Requirements
1. Hard limits (YouTube rejects these): every title — long video, Short, every localized title — at
   most 100 characters; titles and descriptions contain no `<` or `>`; every description at most
   5000 bytes (UTF-8), after the chapter list and Short footer are added the way the uploader adds
   them; tags together at most 500 characters, counted as YouTube counts them (a tag with a space
   counts its two quote marks), for both uploads.
2. Channel rules (from the channel's metadata prompt): exactly 2 title variants; titles and the Short
   title at most 60 characters; 10–15 tags; the title's search keyword within the first 200
   characters of the description; 3–5 hashtags in the description; the Short title not identical to
   the long title.
3. When metadata generation produces a hard-limit break, it generates once more; if the second result
   still breaks one, the video goes to review blocked: the card says which limit and which field, and
   the video cannot be uploaded even if approved. Nothing is cut or rewritten silently.
   Translations are the exception (amended at triage, review round 1 M-2, 2026-12-08): a localized
   title or description that still breaks a limit after its one retry drops only that language, listed
   as a warning on the card — the video is not blocked over one translation (three-byte scripts can
   pass 5000 bytes with a normal English description). The uploader sends no breaking language.
4. Channel-rule breaks do not block: the video goes to review with each break listed as a warning.
5. The uploader checks the hard limits again right before sending; a break stops that upload with the
   reason in the video's history and an alert, and nothing is sent to YouTube. Translations excepted
   (amended, M-2, see requirement 3): a breaking language is not sent and does not stop the upload.
6. The review card shows the validation result per video: passed, warnings (listed), or blocked
   (listed).
7. A read-only channel audit command reports, per channel, a checklist with pass / attention per item:
   title, handle, description (length, first-line hook), keywords, country, default language, made
   for kids, long-upload status, banner set, the "all episodes" playlist (configured and existing on
   YouTube), every sub-niche playlist in `config/channels/<slug>/sub_niches.yaml` (exists on YouTube,
   title), and the imported published titles measured against requirement 1 and 2. It changes nothing
   and spends at most 10 quota units per channel.
8. Live: the audit has run for Mind Patterns and the owner has decided each attention item; then
   Mind Patterns is activated and one pilot video reaches review with its validation result shown.
   This also closes spec 0007 AC-8 (pilot part).

## User experience
- Review card (dashboard `/review`): a validation line under the title — "Metadata: passed", or
  "Metadata: 2 warnings" with the list, or "Metadata: blocked" with the list in the alert colour and
  the approve button explaining that approval will not upload until the metadata is regenerated.
- Audit command output: one line per checklist item, `ok` / `attention` with the reason; no secret.
- States: passed; warnings; blocked; not yet validated (videos made before this change — shown as
  "not validated", the uploader still checks hard limits).
- Design reference: none — the existing review card, one added line.
- Accessibility: the status is text, not colour only.

## Constraints & out of scope
- Sensitive area: Policy guardrails & quality gates (the review gate) (`docs/domain.md`).
- Out of scope: title-writing strategy; editing channel settings via the API; Delta Ledger's audit
  (it has no access yet — the command reports it as such); re-validating already-published videos on
  YouTube (the audit only measures their titles).
- Owner decisions (clarify, 2026-12-08, "evet"): regenerate once then block (no silent truncation);
  hard limits block, channel rules warn; uploader re-checks; audit is read-only; audit scope as in
  requirement 7; result shown on the review card.
- Self-critique folded in: description limit counted after the chapters / Short footer are appended
  (that is what YouTube receives); tag length counted with YouTube's quote rule; a regenerate costs
  one more text request against the daily allowance; videos from before this change are "not
  validated" rather than failed; the audit never prints credentials.
- Split considered (validation, audit, pilot); kept as one — Galip Badem, 2026-12-08: the pilot is
  only meaningful after both, and the audit is small.

## Acceptance criteria
- [x] AC-1 — Each hard limit in requirement 1 is detected at its boundary (100 / 101 characters,
  5000 / 5001 bytes with multi-byte text, 500 / 501 tag characters with quoted tags, `<` and `>`)
  for every field it applies to, including localized titles and the Short.
- [x] AC-2 — Each channel rule in requirement 2 is detected at its boundary (60 / 61, 9 / 10 / 15 / 16
  tags, keyword at character 200 / 201, 2 / 3 / 5 / 6 hashtags, Short title equal to the long title).
- [x] AC-3 — A first result with a hard-limit break triggers exactly one regeneration; a valid second
  result proceeds as passed; a second break leaves the video in review marked blocked with field and
  limit named; no field is truncated; a translation still breaking after its retry drops only that
  language, listed as a warning (amended, M-2).
- [x] AC-4 — Channel-rule breaks reach review as warnings and do not block.
- [x] AC-5 — A blocked video is never uploaded, even when approved; the uploader's own check stops an
  upload with a hard-limit break before any YouTube call, records the reason and alerts; a breaking
  translation is left out of what is sent and does not stop the upload (amended, M-2).
- [x] AC-6 — The review card shows passed / warnings / blocked / not validated with the listed
  reasons, as text.
- [x] AC-7 — The audit command prints the checklist of requirement 7 from YouTube's answers, changes
  nothing (no write call), uses at most 10 quota units per channel, and prints no credential.
- [x] AC-8 — Live: the Mind Patterns audit output is recorded with the owner's decision per attention
  item; after activation one pilot video reaches review with its validation result.

## Definition of Done
- [x] Every acceptance criterion mapped to proof (test or reproducible observation)
- [x] `scripts/check` green
- [x] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [x] Docs / ADRs updated if behavior or architecture changed
- [x] Spec moved to `specs/done/` (it becomes immutable there)

## Scorecard (fill at ship — honest numbers make the process improvable)
| Metric | Value |
|---|---|
| Spec revisions | |
| Fix rounds | |
| Review findings: real / noise / deferred | |
| Regressions introduced | |
| Bugs escaped to production | |

## Scorecard (fill at ship — honest numbers make the process improvable)
| Metric | Value |
|---|---|
| Spec revisions | 2 (A-1 translation exception for requirements 3 and 5; A-2 AC-6 proof location) |
| Fix rounds | 3 (fix-1 review r1; fix-2 review r2, tests; fix-3 VERIFY r1, tests + one CSS line) |
| Review findings: real / noise / deferred | 15 / 3 / 2 (B-15, B-16), 1 accepted (I-1, review r3) |
| Regressions introduced | 0 |
| Bugs escaped to production | 0 so far (pilot reached review; first upload is the owner's call) |
