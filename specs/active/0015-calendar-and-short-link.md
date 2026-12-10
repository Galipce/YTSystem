# Spec 0015 — Publishing calendar and the Short → long-form link

- Status: In progress
- Mode: lite
- Plan: `specs/plans/0015-plan.md`
- Self-critique: done

## Intent
The owner wants Mind Patterns to publish on a fixed weekly rhythm and every Short to send its
viewers to its own long-form video. The 2026-12-09 channel diagnosis found the Shorts carry the
channel while the long-form videos get almost no impressions; a Short pointing at its long-form
is the cheapest way to move that audience. Success: Mind Patterns long-form videos come out on
Monday, Wednesday and Friday at 19:00 New York time, each Short the day after its long-form; every
Short carries a link to its long-form and the owner is reminded to set YouTube's "Related video"
on it; production never runs more than about a week ahead of the calendar. Deliberately NOT done:
setting "Related video" automatically (the YouTube Data API has no field for it — Studio or the
app only), standalone Shorts, a calendar for Delta Ledger, rescheduling videos YouTube already
has, and the decision to un-pause the channel.

Clarify decisions (owner, 2026-12-10): 1 — Mon/Wed/Fri 19:00 ET, the calendar per channel in a
config file, a channel without one keeps today's daily rhythm; 2 — the Short the day after its
long-form; 3 — the automatic "Full video" line plus a Telegram reminder and a dashboard mark for
the manual "Related video"; nothing blocks an upload; 4 — no new video starts while 3 long-form
videos are uploaded and not yet public; 5 — only uploads after deploy follow the calendar, nothing
already on YouTube is changed; 6 — a calendar day without a video stays empty, the next video takes
the next calendar day.

## Requirements
1. **Calendar per channel.** A channel may have a publishing calendar in its own config: the
   weekdays and the local hour (New York time) of its long-form videos, and how many days after
   its long-form a Short comes out. Mind Patterns: Monday, Wednesday, Friday, 19:00; Shorts one day
   later. A channel without a calendar keeps today's behavior: one long-form and one Short per day
   at its hour. A new calendar or a changed one is a config edit and a deploy, no code change.
2. **Long-form slot.** A long-form upload on a calendar channel takes the first calendar day and
   hour that is after the channel's furthest long-form slot already taken and strictly after the
   current moment. It never lands on a day outside the calendar. A calendar day that passed
   without a video stays empty: the slot is never moved back to fill it.
3. **Short slot.** On a calendar channel a Short is scheduled at its own long-form's publish time
   plus the calendar's Short offset, at the same local hour (daylight-saving changes keep 19:00
   local). If that moment is already past at upload, the Short takes the next such Short day
   (a long-form calendar day plus the offset) strictly after now. A Short whose long-form has not
   been uploaded is not sent to YouTube: the upload stops with a reason the owner sees, like a
   metadata break today.
4. **The "Full video" line stays.** Every Short's description keeps ending with
   "Full video: <its long-form's address>" before `#Shorts`, as today.
5. **"Related video" reminder.** Once a Short's own publish time has passed (so the Short and
   its long-form are both public), the owner gets one Telegram message naming the video, with the
   Short's Studio edit address (`https://studio.youtube.com/video/<Short id>/edit`) and the
   long-form's address, asking to set "Related video" on the Short. One message per video: a
   later check sends nothing more; a send that fails (Telegram unreachable or not configured) does
   not count as sent, is logged, and is tried again on the next check. Videos marked as done
   (requirement 6) get no message. Only Shorts uploaded after deploy are covered, and only
   when uploaded after their own long-form: a Short uploaded before its long-form (possible on a
   channel without a calendar) is never listed or reminded.
6. **Dashboard mark.** The dashboard lists the videos whose Short was uploaded after deploy, whose
   Short publish time has passed and whose "Related video" is not marked as set, each with the two
   addresses, and lets the owner mark one as set. A marked video leaves the list and gets no
   reminder. Marking is the owner's statement; nothing checks YouTube.
7. **Production follows the calendar.** On a calendar channel no new video starts while 3 or more
   of its long-form videos are on YouTube with a publish time still in the future (the limit is a
   setting). This adds to BR-20's limits, it never loosens them. A channel without a calendar is
   not affected.
8. **Nothing already on YouTube changes.** Videos uploaded before deploy keep the publish times
   YouTube has; the calendar applies only to uploads after deploy.

## User experience
- Flow: the owner opens the dashboard's list of Shorts waiting for "Related video" (from the
  Telegram reminder or the dashboard navigation), opens the Short in Studio with its link, sets
  "Related video" to the long-form there, comes back and presses "Related video set" on that row.
- States:
  - empty: "No Shorts waiting for a related video." and nothing else;
  - list: one row per video — title, the Short's publish time, the Short's Studio link, the
    long-form's link, the "Related video set" button;
  - after marking: the page reloads without that row;
  - not signed in: the dashboard's existing sign-in (spec 0001), as every page.
- Design reference: none — the flow above is the design; the page uses the dashboard's existing
  layout and styles.
- Accessibility: the button and both links are reachable with the keyboard and have text labels
  (no icon-only control); existing dashboard contrast.

## Constraints & out of scope
- Sensitive area: YouTube credentials & upload (`services/uploader/`, publish times) and the
  policy guardrails (invariant 5, upload cadence).
- Zero cost: no paid service; Telegram and the dashboard already exist.
- The YouTube API quota does not grow: no extra YouTube call per video (the reminder and the mark
  do not call YouTube).
- Out of scope: setting "Related video" through the API (not offered — re-check only if YouTube
  adds it); standalone Shorts; a calendar for Delta Ledger (it stays placeholder with today's
  rhythm); moving or rescheduling videos already on YouTube; un-pausing Mind Patterns; changing
  the review gate or BR-20's existing limits.
- Split: proposed 0015 calendar (with its production limit) and 0016 Short link (reminder and
  mark); kept as one — Galip Badem, 2026-12-10, both rest on the same Short ↔ long-form pairing and
  ship in one deploy; 10 criteria, at the limit.

## Acceptance criteria
- [ ] AC-1 — Mind Patterns long-form slots: last slot Monday 19:00 ET → next Wednesday 19:00 ET;
  last slot Friday → next Monday; no slot yet and now Tuesday 10:00 ET → Wednesday 19:00 ET; no
  slot yet and now Monday 19:30 ET → Wednesday 19:00 ET; every result is a Monday, Wednesday or
  Friday at 19:00 New York time, also across a daylight-saving change.
- [ ] AC-2 — A missed calendar day stays empty: last slot a Monday two weeks ago, now Thursday
  12:00 ET → Friday 19:00 ET this week (not a past day, not Thursday).
- [ ] AC-3 — Short slot: its long-form at Wednesday 19:00 ET → the Short at Thursday 19:00 ET; a
  long-form on the Friday before the November daylight-saving change → the Short Saturday 19:00
  local; a Short uploaded when that moment has passed → the next Tuesday, Thursday or Saturday
  19:00 ET after now.
- [ ] AC-4 — A Short whose long-form is not uploaded is not sent to YouTube: no YouTube call, the
  video's history and the dashboard response name the reason, the video's state is unchanged.
- [ ] AC-5 — A channel without a calendar keeps today's daily long-form and Short slots at its
  hour (the existing uploader schedule tests unchanged and green).
- [ ] AC-6 — Every uploaded Short's description ends with "Full video:
  https://youtube.com/watch?v=<its long-form id>" followed by `#Shorts`.
- [ ] AC-7 — Reminder: one Telegram message with
  `https://studio.youtube.com/video/<Short id>/edit` and the long-form's address once the Short's
  publish time has passed; none before that time, none for a marked video, none on a second check;
  after a failed send, the next check sends it.
- [ ] AC-8 — Dashboard list: the empty state text with no waiting video; a waiting video listed
  with both links and the button; after "Related video set" the row is gone and no reminder
  follows; without sign-in the page and the mark answer with the dashboard's sign-in challenge
  (401, HTTP Basic, spec 0001) like every page, and nothing changes.
- [ ] AC-9 — Production limit: with 3 Mind Patterns long-form videos on YouTube and publish times
  in the future, no new video starts; with 2, one starts when BR-20's limits allow it; a channel
  without a calendar starts videos as before.
- [ ] AC-10 — Deploy changes nothing on YouTube: no YouTube call is made for a video uploaded
  before deploy, its stored publish time is unchanged, and its Short is neither listed (AC-8) nor
  reminded (AC-7).

## Definition of Done
- [ ] Every acceptance criterion mapped to proof (test or reproducible observation)
- [ ] `scripts/check` green
- [ ] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [ ] Docs / ADRs updated if behavior or architecture changed
- [ ] Spec moved to `specs/done/` (it becomes immutable there)

## Scorecard (fill at ship — honest numbers make the process improvable)
| Metric | Value |
|---|---|
| Spec revisions | 2 (revision 1: AC-8 names the 401 HTTP Basic sign-in, review round 1 L-3; revision 2: requirement 5 names a Short uploaded before its long-form, review round 2 Info-1) |
| Fix rounds | 2 (fix-1 from review round 1; fix-2 from review round 2, documentation only) |
| Review findings: real / noise / deferred | 5 / 2 / 1 (review 1: L-1, L-2, I-3, L-3 real, I-2 noise, I-1 → B-26; review 2: Info-1 real, Info-2 noise; review 3 and VERIFY 1: clean) |
| Regressions introduced | 0 known |
| Bugs escaped to production | 0 so far (not deployed at ship) |
