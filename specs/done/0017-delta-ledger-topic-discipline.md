# Spec 0017 — Delta Ledger: topic discipline, titles, sources and calendar

- Status: Shipped
- Mode: lite
- Plan: `specs/plans/0017-plan.md`
- Self-critique: done

## Intent
Delta Ledger carries the risks that Mind Patterns' diagnosis (2026-12-09) found: its title
instructions push one "Why X Quietly Y" shape (Roadmap phase 0.2 already flagged the "Quietly"
titles), nothing stops it from returning to the same company video after video, and its
descriptions do not show where the claims come from. That is the profile YouTube's
inauthentic-content policy demonetises, and for a channel whose promise is "sourced reality
check" a missing source list is also a trust problem. The owner wants the channel, before it is
un-paused, to make only videos whose main actor it has not covered recently, with titles that do
not collapse into one template, a sources block in every description, and an upload pace that
fits the pilot (at most 2 long-form videos a week). Success: no idea repeating a recent main
actor reaches a script, no video with a template title or without its sources reaches review, and
uploads land on the calendar. Not in this spec: the YouTube connection (owner), un-pausing the
channel, video length (stays 9–13 min until the channel's own diagnosis), thumbnails, old videos,
Mind Patterns.

## Requirements
1. **Main actor.** Every Delta Ledger idea names one main actor — the company, organisation or
   person its claim is about (as spec 0014 already asks). Two actor names are the same actor when
   they match after ignoring letter case, punctuation, a leading "The" and a trailing corporate
   suffix (Inc, Corp, Corporation, Co, Company, Ltd, LLC, PLC, Group, Holdings). The owner can
   declare further names the same actor (e.g. "Google" = "Alphabet"); the owner's list always
   wins.
2. **No recent repeat.** An idea whose main actor is the same as the main actor of any of the
   channel's **last 8 long-form videos** is refused before any script is written. "Last 8" counts,
   newest first: the channel's videos in production, in review, approved or uploaded and not yet
   published (a rejected video does not count), then its published long-form videos by publish
   date. A refused idea is retried at most once per trigger; after a second refusal the channel's
   idea generation waits for its next scheduled trigger (as spec 0013 — the "next starts at once"
   of spec 0011 does not apply to a refused idea), and the refusal is logged; no Telegram message.
   A Short shares its own long-form video's main actor; that is not a repeat.
3. **Published videos are counted.** Every published Delta Ledger long-form video is given its
   main actor (or "no single actor") once — at deploy for the videos already imported, and for
   every video imported later. The result is written where the owner can read it; an owner's
   correction always wins over the automatic one and survives a re-run. "No single actor" never
   counts as a repeat; a new idea always names an actor (spec 0014).
4. **Titles.** Every long-form title variant names the main actor within its first 4 words (the
   same matching as requirement 1, so "Why Nvidia …" passes). No title — long-form variant or
   Shorts title — contains the word "quietly" (any letter case). The first 3 words of a long-form
   title variant (letter case and punctuation ignored) may not equal the first 3 words of any of
   the channel's last 15 long-form titles (counted as in requirement 2). The channel's
   instructions no longer present "Quietly" or any single title shape as the winning one. A break
   gets one rewrite, then the video is rejected and replaced (spec 0008 / spec 0011).
5. **Sources block.** Every script comes with the list of the named sources it cites: at least 3
   distinct sources, each one line naming who published it and what it is (e.g. "Microsoft, FY2026
   Q1 earnings call" or "U.S. Bureau of Labor Statistics, Job Openings and Labor Turnover Survey,
   October 2026"); two lines naming the same publisher and the same document count once. The
   system — never the model writing metadata — ends every description (long-form, Short, and each
   translation, in English and unchanged) with a "Sources:" block listing them, one per line. A
   video whose description lacks the block, carries a different list, or lists fewer than 3
   distinct sources breaks the channel's metadata rules: it does not reach review and is never
   uploaded. The system does not check that a source exists or says what the script claims; the
   owner checks that at review, and the review screen shows the list.
6. **Calendar.** Delta Ledger publishes long-form videos on Tuesday and Thursday at 19:00 New York
   time, each Short the day after its own long-form at the same hour, with every rule of BR-23
   (first free slot after the furthest one taken, at most 3 long-form videos scheduled ahead,
   `PUBLISH_LEAD_MINUTES`, the Related-video reminder and dashboard mark).

## User experience
none — no new screen. The owner sees the effect in the review queue (titles, the "Sources:" block
in the description), in the logs (refused ideas) and in the readable main-actor mapping of
published videos; the calendar shows in the scheduled publish times and on `/related-videos`.

## Constraints & out of scope
- Sensitive area: Policy guardrails & quality gates (`docs/domain.md`) — this spec only tightens
  them for Delta Ledger; no metadata rule, originality check or review step is loosened.
- Claude allowance: the main-actor check, the title rules and the sources check cost no Claude
  request; a refused idea costs at most the request that produced it plus one retry. Mapping
  published videos to their main actor may use Claude: at most one request per import run, and at
  most 3 once at deploy.
- The channel stays placeholder or paused throughout; un-pausing is the owner's step after this
  spec ships and the channel's diagnosis is read. If the channel's YouTube keys are not in place
  at deploy, the mapping of requirement 3 runs at the first import instead.
- Videos already in review or approved keep their current metadata; the owner decides them at
  review. The rules apply to every idea and every metadata run after deploy.
- Mind Patterns is unchanged (its concept list, titles, source line and calendar stay as they are).
- Out of scope: video length and hooks (spec 0014's 9–13 min stays until the diagnosis — then a
  config edit); thumbnails; checking sources on the web; making old videos private or retitling
  them (owner, in Studio); Delta Ledger playlists; the channel diagnosis itself.
- Split: proposed 0017 (topic, titles, sources) + a calendar change; kept as one — Galip Badem,
  2026-12-10, the calendar is one config file on spec 0015's mechanism and a split adds a review
  round without reducing risk.
- No code check that a source is named in the narration (heuristic, false rejects); the owner
  checks sources at review (self-critique S4, 2026-12-10).
- Title rule: the main actor within the first 4 words rather than as the first word, so the
  channel's measured "Why <actor> …" shape stays allowed (self-critique S1, owner 2026-12-10).

## Acceptance criteria
- [x] AC-1 — An idea whose main actor matches one of the last 8 long-form videos (requirement 2's
  order) is refused before any script request; it is retried once in the same trigger; after a
  second refusal no further idea is requested until the next scheduled trigger, the refusal is
  logged, and no Telegram message is sent.
- [x] AC-2 — Boundaries of the window: the same actor as the 9th newest long-form video is
  accepted; a rejected video's actor is never counted; a Short never counts as a repeat of its own
  long-form.
- [x] AC-3 — Actor matching: "NVIDIA Corp.", "Nvidia" and "The Nvidia Corporation" are one actor;
  "Google" and "Alphabet" are one actor only when the owner's list says so; "Meta" and "Metaculus"
  are different actors.
- [x] AC-4 — Mapping: after the deploy run every published Delta Ledger long-form video has a main
  actor or "no single actor", readable by the owner; an owner's correction survives a re-run; an
  import with no new video spends no Claude request; an import with new videos spends at most one.
- [x] AC-5 — Titles: a long-form variant naming the main actor within its first 4 words passes
  ("Why Nvidia …"); one naming it as word 5 or later, or not at all, is a break.
- [x] AC-6 — "quietly", "Quietly" or "QUIETLY" in any long-form variant or the Shorts title is a
  break.
- [x] AC-7 — A long-form variant whose first 3 words equal those of any of the last 15 long-form
  titles (case and punctuation ignored) is a break; equal to the 16th newest only is not a break.
- [x] AC-8 — A break of AC-5/6/7 gets exactly one rewrite with all reasons together; a second break
  rejects the video and starts a replacement under BR-20's limits.
- [x] AC-9 — Sources: a video whose script cites 3 or more distinct sources gets the identical
  "Sources:" block, added by the system, at the end of its long-form description, its Short's
  description and every translated description; the review screen shows it.
- [x] AC-10 — A missing block, a block that differs from the script's list, or fewer than 3
  distinct sources (two lines with the same publisher and document count once) keeps the video
  from review and from upload.
- [x] AC-11 — Calendar: on a fixed clock, Delta Ledger long-form uploads take Tuesday/Thursday
  19:00 New York slots (correct across a daylight-saving change), each Short the next day at
  19:00; a fourth long-form video does not start while 3 are scheduled ahead.
- [x] AC-12 — Mind Patterns' behaviour is unchanged: its existing tests stay green untouched, and
  a Mind Patterns idea, title and description are checked exactly as before.

## Definition of Done
- [x] Every acceptance criterion mapped to proof (test or reproducible observation)
- [x] `scripts/check` green
- [x] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [x] Docs / ADRs updated if behavior or architecture changed (`docs/domain.md` BR-21/BR-23, `docs/current-state.md` deploy note)
- [x] Spec moved to `specs/done/` (it becomes immutable there)

## Scorecard (fill at ship — honest numbers make the process improvable)
| Metric | Value |
|---|---|
| Spec revisions | 0 after approval |
| Fix rounds | 2 (fix-1 from review round 1; fix-2 from VERIFY V-1, test only) |
| Review findings: real / noise / deferred | 4 / 1 / 0 (review 1: M-1, L-1, L-2 real; review 2: clean; VERIFY: V-1 real, V-2 noise, V-3 the post-deploy AC-4 observation, taken) |
| Regressions introduced | 0 known |
| Bugs escaped to production | 0 so far (deployed 2026-12-11; deploy ran the import before the migration once - stopped, migrated, re-started; no data written) |
