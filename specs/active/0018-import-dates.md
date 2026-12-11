# Spec 0018 — Published-video import: finish without page reads, dates from a free source

- Status: In progress
- Mode: lite
- Plan: `specs/plans/0018-plan.md`
- Self-critique: done

## Intent
The owner re-runs the published-video import (`--import-published`) after every deploy that needs
it: spec 0017 left Mind Patterns' 122 rows without a kind (long-form or Short), and Delta Ledger's
first import will map its main actors. On the home server the import now gets stuck: for every
video whose listing carries no date it opens the video's own page, YouTube answers "Sign in to
confirm you're not a bot", and that happens for rows the system already has, about 122 times per
run. Success: a re-run always finishes, fills the kind of every known video from the channel's
listing, never opens a page for a row it already has with a date, and gives a new video (and the
3 known rows without one) a publish date from a free source YouTube does not block — or reports
it as undated. Not done here: the upload flow, a new import design, and the "No supported
JavaScript runtime" warning while the listing still works.

## Requirements
1. **Known rows.** A video already kept for the channel is never re-read from its own page when it
   has a publish date. Its kind, when missing, is filled from the tab it is listed on (/videos →
   long-form, /shorts → Short). Its title and an existing date are never changed or cleared.
2. **Dates for videos without one.** A new video whose listing has no date, and a known video kept
   without a date, get their date from a free, public source that does not need the owner's
   sign-in and that YouTube does not answer with a bot check. Reading the video's own page may stay
   as one attempt, but a refusal there never stops the run.
3. **No date found.** A video whose date no source gives is still kept, with its title and kind;
   its date stays empty and it is counted as undated in the run's report.
4. **Report.** Each run ends with one summary per channel: videos listed, new rows added, kinds
   filled, dates filled, rows still undated. A per-video line appears only for a video that stays
   undated, naming its id.
5. **Listing refused.** When the channel's listing itself cannot be read, the run stops for that
   channel with a message naming the channel and the reason; rows already kept are unchanged.
6. **Spec 0017 unchanged.** The import's actor mapping for a channel with actor rules (Delta
   Ledger) behaves as spec 0017 says: no new long-form row → no Claude request; new rows → at
   most one.
7. **Cost.** Zero cost: no paid service, no new account, and no YouTube Data API call — the import
   spends no quota, as spec 0007 designed it (owner, 2026-12-11), so this work stays outside the
   Quota sensitive area.

## User experience
none — no user interface. The owner runs the import on the server and reads the printed summary.

## Constraints & out of scope
- Out of scope: the "No supported JavaScript runtime" warning (handled only if the listing itself
  breaks — then a separate piece of work); signing in to YouTube or passing the owner's cookies to
  any tool; the upload flow; re-designing the import or changing which channels it runs for.
- A date from the free source may be less precise than today's (a day instead of a second); that
  is accepted. Ordering of videos published on the same day is not specified here.
- A free source may cover only a channel's most recent videos; an older video it does not cover
  follows requirement 3.
- The owner runs the import on the server after the deploy (`docs/current-state.md` deploy note).
- No run-time limit is set: removing the page reads for known rows (AC-1, AC-2) is the fix for the
  slow runs. Whether the free source is asked before or after the one page attempt is the plan's
  choice (owner, 2026-12-11).
- Sensitive area: none (no upload, no quota, no quality gate).

## Acceptance criteria
- [ ] AC-1 — With every page read refused, a re-run over a channel whose 122 listed videos are all
  kept already (119 with a date, none with a kind) finishes, and every one of the 122 rows ends
  with the kind of the tab it was listed on.
- [ ] AC-2 — A known row that has a date causes no page read and no free-source request; its title
  and date are unchanged after the run.
- [ ] AC-3 — A new video whose listing has no date and whose page read is refused gets the date
  the free source gives for it.
- [ ] AC-4 — A known row without a date gets the free source's date when the source has one; when
  no source has one it stays empty and is counted as undated.
- [ ] AC-5 — A new video no source dates is kept with title and kind, date empty; the report counts
  it as undated and prints its id.
- [ ] AC-6 — The summary per channel names videos listed, rows added, kinds filled, dates filled
  and rows still undated, with the right numbers for a run mixing AC-1…AC-5's cases.
- [ ] AC-7 — A listing that cannot be read stops that channel with a message naming it and the
  reason; no row changes.
- [ ] AC-8 — No YouTube Data API call is made during an import (quota unchanged).
- [ ] AC-9 — Spec 0017's mapping is unchanged: a Delta Ledger import with no new long-form row
  spends no Claude request, one with new rows at most one (0017's tests stay green, unedited).
- [ ] AC-10 — On the home server after deploy, `--import-published` finishes for Mind Patterns; all
  122 rows have a kind; the printed summary shows the dates filled and rows still undated
  (observation, pasted into the PR).

## Definition of Done
- [ ] Every acceptance criterion mapped to proof (test or reproducible observation)
- [ ] `scripts/check` green
- [ ] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [ ] Docs / ADRs updated if behavior or architecture changed
- [ ] Spec moved to `specs/done/` (it becomes immutable there)

## Scorecard (fill at ship — honest numbers make the process improvable)
| Metric | Value |
|---|---|
| Spec revisions | 0 after approval |
| Fix rounds | 0 |
| Review findings: real / noise / deferred | 0 / 3 / 0 (review 1: Info-1, Info-2 noise; VERIFY: V-1 noise, V-2 the post-deploy AC-10 observation, taken) |
| Regressions introduced | 0 known |
| Bugs escaped to production | 0 so far (deployed 2026-12-11; the import finished in 16 s, every row has a kind) |
