# Spec 0024 — Search-first topics and titles, a number-first opening, audio language and channel hygiene

- Status: In progress
- Mode: lite
- Plan: `specs/plans/0024-plan.md`
- Self-critique: done

## Intent
The owner wants both channels' long-form videos to be found: by YouTube's recommendations and by
search. A read-only audit on 2026-12-16 (YouTube Analytics and Data API) showed why they are not.
YouTube did test Delta Ledger in September 2026 (TSMC Arizona: 641 Browse views, Nvidia Blackwell:
305), but the average view was 14–15% and 59% of viewers were gone 29 seconds into the 584-second
TSMC video, so the test stopped. Search is the only steady source on both channels, and only for
concrete searched terms: company, product and event names on Delta Ledger (`tsmc arizona`, `xeon`),
concept names on Mind Patterns (`temporal discounting`, `strange situation`). Those September
videos came before the opening rules of spec 0014, so this spec does not claim the current
opening fails. It sharpens the opening and measures it. Success: every long-form video targets a
searched term that leads its title, its opening states the strongest number or claim in the first
sentence, its audio language is declared, and both channels' playlists and keywords match today's
topics. Thirty-second retention is measured weekly, so the opening is judged by data. Not done
here: thumbnails, video length, cadence, Shorts packaging, a new channel.

## Requirements
1. **The measurement window restarts** (owner, 2026-12-16; spec 0021 Requirement 4 forbids format
   changes during its window). The spec 0021 window restarts on the first Monday (00:00
   Europe/Istanbul) after this spec is deployed, for eight weeks. Thresholds, the decision rule
   and the judged-video definition of spec 0021 stay as written; only the dates move. Videos
   published before the restart (from 2026-12-14 to the restart) are not judged. The scorecard
   and the week-8 report state the restart and its reason. Scorecards already sent are not resent
   or changed.
2. **Every idea targets a searched term.** Each long-form idea names one search term it targets:
   on Delta Ledger, a company, product or event name (with an optional qualifier, e.g. "tsmc
   arizona"), asked for by the prompt and judged on the ideas that get a script (plan 0024 A-8); on Mind Patterns, a concept name (e.g. "temporal discounting"). The term counts as
   searched when, at the time the idea is chosen, YouTube's search suggestions for the term
   itself contain a suggestion that equals the term or starts with it, ignoring letter case. The
   check costs nothing; no paid service is added.
3. **When no searched term is found.** Each failed check counts as one attempt. If after 3
   attempts no idea has a searched term, the idea that the idea generator ranked first among
   those 3 attempts is used. The review card marks that video "no search demand found", and the
   owner decides at review as today. Production never stops for this, and the daily cadence
   (spec 0022) holds. When the suggestion source does not answer (error, timeout, refusal), the
   check is not a failed attempt: the idea is used and its review card shows "search demand not
   checked".
4. **The title leads with the target term.** Both long-form title variants start with the
   video's target search term, word for word, ignoring letter case. A title that does not is
   refused and written again. This replaces two rules: the Delta Ledger rule that the main actor
   appears in the first 4 words (spec 0017) and the Mind Patterns rule that the title opens with
   the concept and ": " (spec 0013). The target term already names the actor or concept.
5. **No title template.** A long-form title is refused and written again when:
   - it matches the shape "Why … Quietly …";
   - it matches the shape "<Name> Said/Says … . What/Did/Do/Does …?";
   - it has the same shape as any of the channel's last 10 long-form titles.
   "Same shape" means: once the target term is removed, the first three remaining words are the
   same, ignoring letter case. The policy rules on misleading titles (`docs/domain.md`) stay: a
   title must be something the video's sourced evidence supports.
6. **The opening states the strongest number or claim first.** On top of the spec 0014 opening
   rules, which stay (first sentence at most 20 words, no greeting or preamble in the first 75
   words, the main actor named):
   - **Delta Ledger:** the first sentence contains at least one number. A number is a figure
     written in digits or a spelled-out number or ratio word (e.g. "two-thirds", "percent",
     "billion"). This part is checked by code. The script-writing rules also require the first
     75 words to state both the actor's claim and a figure that is its own or tests it, or that
     it came with zero figures (A-7). Code does not check
     that part; it is checked by reading real scripts (AC-6b).
   - **Mind Patterns:** the first sentence describes a concrete situation the viewer is in, and
     the concept's name appears within the first 40 words.
   - **Both:** the first 75 words do not open with background or history. The opening is not
     "In <year>…", "Back in…", "For decades…", "To understand…" or "Let's start with…".
   A script that breaks a rule goes back for a rewrite, as spec 0014 scripts do today.
7. **Thirty-second retention on the scorecard.** The weekly scorecard (spec 0021) shows, for each
   long-form video in the window, the share of viewers still watching at 30 seconds, read from
   YouTube Analytics. YouTube reports retention at points along the video's length, not per
   second, so the value is the point at 30 seconds or the nearest point before it. A video with
   no retention data yet shows "no data yet", never a number. The scorecard also shows the
   channel median.
8. **Audio language is declared.** Every upload, long-form and Short, declares English as its
   audio language.
9. **Audio-language backfill.** Every existing video on both channels that has no declared audio
   language gets English. The backfill:
   - changes only the audio language and leaves everything else on YouTube as it is, including
     titles the owner changed in Studio;
   - updates at most 100 videos per channel per day;
   - stops for the day before the channel's remaining daily quota would fall below 7,000 units
     (a full day of uploads: two long-form videos and their Shorts, about 3,450 units each pair, plus
     a margin), so it never makes an upload wait or fail for quota;
   - skips a video that already has an audio language;
   - can be run again safely, and a second run changes nothing.
10. **Playlists follow today's topics.** On both channels:
    - every sub-niche that is not retired has its own public playlist;
    - every published video that has a sub-niche is in its sub-niche's playlist;
    - a published video with no sub-niche (for example an imported older video) is not added to a
      playlist and appears in the approval list as "no sub-niche";
    - new videos keep being added automatically on upload, as today.
    Mind Patterns' playlists for retired (clinical) sub-niches become private, not deleted. Their
    videos stay published.
11. **Channel keywords follow today's topics.** Each channel's keywords are rebuilt from its
    non-retired sub-niches (and, on Mind Patterns, its concepts), within YouTube's keyword limit.
    Retired clinical terms are left out.
12. **The owner approves channel changes first.** The playlist and keyword changes (Requirements
    10–11) are first shown to the owner as an exact list on one dashboard page: playlists to
    create, to make private, videos to add, videos with no sub-niche, the old and new keywords.
    The page has one "Approve" and one "Decline" button; the approval is one-off. Nothing changes
    on YouTube until the owner approves that list. Without approval, nothing is applied.

## User experience
- **Flow (review card):** the owner opens a video for review as today. The card shows the target
  search term, and "no search demand found" when Requirement 3 applied.
- **Flow (scorecard):** the weekly Telegram scorecard and the dashboard scorecard page show the
  restart note (Requirement 1) and a "still watching at 30 s" line per long-form video plus the
  channel median (Requirement 7).
- **Flow (channel changes):** the owner opens the dashboard page with the exact list of playlist
  and keyword changes and presses "Approve" or "Decline" once (Requirement 12).
- **States:** review card with a searched term · review card with "no search demand found" ·
  review card with "search demand not checked" ·
  scorecard retention known · retention "no data yet" · channel-change list waiting for approval
  · applied · declined (nothing changed).
- **Design reference:** none — the flow above is the design; existing card and scorecard layouts
  gain one line each.
- **Accessibility:** text lines only, readable without color.

## Constraints & out of scope
- Sensitive area: YouTube credentials & upload (the upload's audio language, the backfill's
  video updates, channel playlists and keywords).
- Sensitive area: Quota (the backfill's daily cap, Requirement 9).
- Sensitive area: Policy guardrails & quality gates (title and opening rules; no misleading
  titles; refusals must not be loosened to pass).
- Zero cost: no paid service, no paid search-volume tool.
- Out of scope: thumbnails and their A/B tests (spec 0023); video length and cadence; Shorts
  titles and openings; channel description, banner and country (country stays the owner's real
  residence); end screens (YouTube's API cannot set them; the owner adds them in Studio); the
  four already-made videos with old thumbnails.
- Spec 0021 is shipped and immutable. Its window dates move by this spec (Requirement 1), not by
  editing spec 0021.
- Split: proposed 0024a (audio language + channel hygiene, Requirements 8–12) and 0024b
  (search-first topics, titles, opening, retention line, window restart, Requirements 1–7); kept
  as one by the owner, 2026-12-16, to ship all four changes at once and restart the measurement
  window a single time.

## Acceptance criteria
- [ ] AC-1 — After deploy, the measurement window starts on the first Monday after the deploy
  date and ends 8 weeks later. Thresholds and the decision rule are unchanged. Videos published
  before the restart are not judged. The scorecard and the week-8 report state the restart. Unit
  tests cover a deploy on a Monday, a Wednesday and a Sunday.
- [ ] AC-2 — Every new long-form idea on both channels records a target search term. On Mind
  Patterns it is a concept name; on Delta Ledger the prompt asks for a company, product or event name,
  and every idea that gets a script has one (amended by the owner 2026-12-31, plan 0024 A-8).
- [ ] AC-3 — An idea whose term no suggestion equals or starts with (ignoring case) counts as a
  failed attempt. After 3 failed attempts the idea ranked first among the 3 is used and its
  review card shows "no search demand found". The daily cadence still produces the video (tests
  with a fake suggestion source: 0, 1 and 3 failures; an exact match, a prefix match, a case-only
  difference).
- [ ] AC-3b — When the suggestion source errors, times out or refuses, no attempt is counted,
  the idea is used, and its review card shows "search demand not checked".
- [ ] AC-4 — Every long-form title variant starts with the target term, ignoring case. A variant
  that does not is refused and written again (unit tests: match, a case-only difference, the term
  in the middle of the title, an empty term).
- [ ] AC-5 — Titles of the shapes "Why … Quietly …" and "<Name> Said/Says … . What/Did/Do/Does …?"
  are refused. A title whose first three words after the target term equal those of one of the
  channel's last 10 long-form titles is refused; the 11th-most-recent title does not count (unit
  tests, including the four December Delta Ledger titles).
- [ ] AC-6 — A Delta Ledger script whose first sentence has no number goes back for a rewrite.
  Digits, "two-thirds", "percent" and "billion" each count as a number; a first sentence without
  any is refused (unit tests).
- [ ] AC-6b — At VERIFY, the openings of 5 real Delta Ledger scripts made after the change are
  read: each states, within its first 75 words, the actor's claim and a figure that is the claim's
  own or tests it, or says the claim came with zero figures (rule of plan 0028 A-2; amended by the
  owner 2026-12-31, plan 0024 A-7).
- [ ] AC-7 — A Mind Patterns script whose concept name first appears after word 40 goes back for
  a rewrite. Word 40 passes, word 41 is refused.
- [ ] AC-8 — On both channels, a script whose first 75 words open with "In <year>", "Back in",
  "For decades", "To understand" or "Let's start with" goes back for a rewrite. The spec 0014
  opening checks still refuse what they refused before.
- [ ] AC-9 — The weekly scorecard shows each long-form video's share still watching at 30 s and
  the channel median. The value is the retention point at 30 s or the nearest one before it
  (unit tests: a 584 s video, a 200 s video). A video without data shows "no data yet", and the
  median ignores it.
- [ ] AC-10 — Every new upload, long-form and Short, carries English as its declared audio
  language, read back from YouTube after a real upload.
- [ ] AC-11 — The backfill sets English on every video with no audio language. Afterwards, a
  read of both channels shows every video with English.
- [ ] AC-12 — On a backfilled video, title, description, tags, category and privacy are identical
  before and after, read back from YouTube. This includes a video whose title was changed in
  Studio.
- [ ] AC-13 — The backfill updates at most 100 videos per channel per day. It stops for the day
  before the channel's remaining quota would fall below 7,000 units (unit tests: remaining 7,050
  allows one update, 7,049 allows none). A second run changes no video.
- [ ] AC-14 — On both channels, every non-retired sub-niche has a public playlist, and every
  published video with a sub-niche is in its playlist. A video with no sub-niche is in no new
  playlist and is listed as "no sub-niche" on the approval page. Mind Patterns' retired sub-niche
  playlists are private and still exist.
- [ ] AC-15 — Each channel's keywords hold no retired clinical term and fit YouTube's keyword
  limit.
- [ ] AC-16 — Before approval, no playlist or keyword change reaches YouTube. After the owner
  declines, nothing has changed. After approval, exactly the shown list is applied.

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
