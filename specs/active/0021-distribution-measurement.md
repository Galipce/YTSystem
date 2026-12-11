# Spec 0021 — Eight-week distribution measurement

- Status: In progress
- Mode: lite
- Plan: `specs/plans/0021-plan.md`
- Self-critique: done

## Intent
The owner wants a numeric answer to one question: did the format work of specs 0013–0019 fix the
distribution problem found on 2026-12-09 (Mind Patterns long-form got a median of 31 thumbnail
impressions per video, 10.6 watch-hours in 4.5 months)? Both channels are live again with the new
format, so the next eight weeks are the test. Success thresholds are fixed before the window
starts, the format is not changed during it, the owner sees a scorecard every week, and at week 8
the system gives a decision — continue, change or stop — judged on Mind Patterns. The same
decision is the distribution gate for reopening the AI-series idea (owner, 2026-12-11). Not done
here: any change to the format, topics or cadence; a new channel; paid analytics tools.

## Requirements
1. **A fixed window.** The measurement window starts on Monday 2026-12-14 (00:00 Europe/Istanbul)
   and lasts eight calendar weeks, ending Sunday 2027-02-07. Its start date, end date, thresholds
   and decision rule are written down before it starts and do not change during it; a change is a
   spec change, never a quiet edit. If this spec ships after the start, the window does not move:
   the first scorecard covers the weeks already passed.
2. **Fixed thresholds, one set** (owner, 2026-12-12; replaces both earlier sets — the 2026-12-09
   diagnosis set and the 2026-12-11 AI-series gate). At week 8, the **judged videos** are Mind
   Patterns long-form videos published in weeks 1–6 of the window (so each has had at least two
   weeks to collect impressions). They are judged against: median thumbnail impressions per video
   ≥ 300, median click-through rate ≥ 3%, median average percentage viewed ≥ 30%, and at least
   15% of their combined views from Browse features plus Suggested videos. A decision needs at
   least 10 judged videos; fewer means the result is "not enough videos", not a pass. A video that
   is deleted or made private or unlisted during the window is not judged and is listed in the
   report.
3. **The decision rule** is written before the window and applied mechanically at week 8. The
   2026-12-09 baseline was a median of 31 impressions; its double, **62**, is a fixed number:
   - **continue** — all four thresholds met;
   - **change** — median impressions ≥ 300 but any other threshold missed (packaging or content
     problem), or median impressions from 62 up to 299;
   - **stop** — median impressions below 62: the niche or channel does not get distribution;
     the report proposes the next step (niche change or ending the channel), the owner decides.
   The AI-series gate counts as passed only on **continue**.
4. **Format freeze.** During the window no change to titles, lengths, structures, topics,
   look, cadence or publishing hour is shipped for either channel. Bug fixes, policy and quality
   fixes are allowed. Every change merged to master during the window is listed in the weekly
   scorecard and in the week-8 report, so the owner can judge whether it touched the format.
5. **Weekly scorecard.** Every Monday at 09:00 Europe/Istanbul the owner receives one Telegram
   message and sees the same scorecard on the dashboard, for each channel: long-form videos
   published so far in the window; median impressions, median click-through rate, median
   percentage viewed, share of views from Browse plus Suggested; Shorts published and their views;
   subscribers gained; Partner Programme progress; and each threshold marked met / not met / not
   enough data so far. It shows "week N of 8" and "data as of <date>" (YouTube data lags by a few
   days; the date is the latest day the numbers cover).
6. **Where impressions and click-through come from.** The YouTube Analytics data the system
   collects today holds no impressions or click-through (2 of 2 collected rows have them empty,
   checked on the server 2026-12-12). The source is the YouTube Studio "Content" export (the same
   zip used on 2026-12-09), which the owner uploads on the dashboard scorecard page, about 2
   minutes a week (owner, 2026-12-12). An automated source (YouTube Reporting API reach reports)
   may replace the upload only if PLAN shows it works with no new paid service. A week whose
   impressions data is missing still sends the scorecard, marks those lines
   "no Studio data this week" and never invents a number.
7. **Week-8 decision report.** On the first scorecard day after the window ends (Monday
   2027-02-08), the owner gets the report on the dashboard and a Telegram summary: each threshold
   with its value, the number of judged videos, the decision (continue / change / stop / not
   enough videos), the videos left out and why, the changes merged during the window, and Delta
   Ledger's numbers for comparison (not part of the decision).
8. **Partner Programme progress** is shown against the thresholds that apply to the channel's
   application date (for applications after 2027-02-01: 8,000 public long-form watch hours in 12
   months or 20M Shorts views in 90 days, plus subscribers) — the numbers shown come from YouTube
   data, never estimated.

## User experience
- Flow: Telegram message every week → the owner opens the dashboard scorecard page → (if the
  Studio export is the source) uploads the week's export there → at week 8 reads the decision
  report on the same page.
- States: window not started yet (shows start date and thresholds); in progress (week N of 8);
  a week without Studio data (lines marked, upload prompt shown); upload refused (wrong or
  unreadable file, the reason shown, nothing changed); window ended (decision report).
- Design reference: none — the flow above is the design; the page follows the existing dashboard
  layout.
- Accessibility: the page works by keyboard; met / not met is written as text, not shown by
  colour only.

## Constraints & out of scope
- Zero cost: no paid analytics tool or service.
- Read-only toward YouTube: nothing here uploads, edits or changes a video or channel.
- The weekly scorecard never blocks production; a failed scorecard run sends one Telegram error
  line and retries at the next run.
- Out of scope: changing the format during the window; acting on the decision (that is a new spec
  once the owner decides); a new channel; the AI series itself; Studio export automation by
  browser scraping.

## Acceptance criteria
- [ ] AC-1 — Before the window starts, its start date, end date, thresholds and decision rule are
  shown on the scorecard page; the page refuses an edit of any of them during the window.
- [ ] AC-2 — On the scorecard day, one Telegram message per week carries both channels' scorecards
  with every line of Requirement 5 and "week N of 8"; the dashboard shows the same numbers.
- [ ] AC-3 — Weekly medians and shares are computed only over long-form videos published inside
  the window, and the week-8 decision only over judged videos (weeks 1–6); a Short, a video
  published before the start or in weeks 7–8, and a deleted, private or unlisted video never enter
  the decision — the last kind is listed in the report (tested with a fixture that mixes them).
  Every scorecard shows "data as of <date>".
- [ ] AC-4 — A week with no impressions data shows "no Studio data this week" on those lines and
  no number; a refused upload shows its reason and leaves stored data unchanged.
- [ ] AC-5 — The week-8 decision follows Requirement 3 for each boundary: all four met → continue;
  impressions 300 with CTR 2.9% → change; impressions 299 → change; impressions 61 → stop;
  62 → change; 9 judged videos → not enough videos; 10 → a decision (unit tests on the rule).
- [ ] AC-6 — Every change merged to master during the window appears in the next weekly scorecard
  and in the week-8 report.
- [ ] AC-7 — Partner Programme progress shows the channel's real watch hours, Shorts views and
  subscribers from YouTube data against the thresholds of Requirement 8.
- [ ] AC-8 — A failed scorecard run sends one Telegram error line, does not stop any production
  stage, and the next run sends the scorecard.

## Definition of Done
- [ ] Every acceptance criterion mapped to proof (test or reproducible observation)
- [ ] `scripts/check` green
- [ ] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [ ] Docs / ADRs updated if behavior or architecture changed
- [ ] Spec moved to `specs/done/` (it becomes immutable there)

## Scorecard (fill at ship — honest numbers make the process improvable)
| Metric | Value |
|---|---|
| Spec revisions | 1 before approval (self-critique S-1…S-4, G-1…G-4 folded in); 0 after |
| Fix rounds | 3 (fix-1: review round 1; fix-2: review round 2; fix-3: one docstring, review round 3) |
| Review findings: real / noise / deferred | 15 / 3 / 1 (review 1: H-1, H-2, M-1..M-3, L-1, L-2, L-4 real, M-4 investigated then fixed, I-1 noise, L-3 deferred B-32; review 2: Low-1..Low-3, Info-1, Info-4 real, Info-2, Info-3 noise; review 3: Info-1 real) |
| Regressions introduced | 0 known |
| Bugs escaped to production | 0 so far (not deployed yet); the M-4 live probe caught a content-type name bug that fakes could not |
