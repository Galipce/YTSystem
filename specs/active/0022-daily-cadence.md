# Spec 0022 — Daily cadence: one long-form and one Short a day per channel (mini)

- Status: In progress
- Mode: lite
- Plan: `specs/plans/0022-plan.md`
- Self-critique: done
- Source: owner request 2026-12-12 (chat) — "every upload lands on a later day; I want 1 long + 1 short a day on every channel, times per channel"
- Supersedes: 0015/AC-1, 0015/AC-3 (Mind Patterns days and the Short-the-day-after rule), 0017/AC-11 (Delta Ledger Tue/Thu, Short the next day), 0019/AC-5 ("the days, the Short-the-day-after rule … unchanged")

## Intent
Today the calendars of specs 0015/0017/0019 publish Mind Patterns long-form videos on Monday,
Wednesday and Friday and Delta Ledger's on Tuesday and Thursday, each Short the day after its
long-form. The owner sees every upload pushed to a later day and wants every channel to publish
one long-form and one Short **every day**, at the channel's own hours, the Short **the same day,
one hour before its own long-form**. It must ship and be deployed before spec 0021's measurement
window starts (Monday 2026-12-14 00:00 Europe/Istanbul = Sunday 2026-12-13 21:00 UTC), because
0021 requirement 4 freezes cadence and publishing hours during the window.

New calendars (New York local time, `minute_window` 45 stays):

| Channel | Days | Short | Long-form |
|---|---|---|---|
| Mind Patterns | every day | 18:MM | 19:MM |
| Delta Ledger | every day | 11:MM | 12:MM |

`MM` is the day's minute from spec 0019 (0–45, a hash of channel, day and the long-form hour); a
Short takes **the same minute** as its long-form's slot that day, so the two are exactly one hour
apart.

## Changed behavior
- [ ] CB-1 — **Calendar file.** `calendar.yaml` takes an optional `shorts_hour` (0–23). Without it
  the Short keeps the long-form hour (today's rule). With `shorts_offset_days: 0` the `shorts_hour`
  must be before the long-form `hour`; a value outside 0–23, or a same-day Short not before its
  long-form, stops loading with a message naming the file and the field. Mind Patterns' and Delta
  Ledger's shipped files hold the table above: all seven weekdays, `shorts_offset_days: 0`,
  `shorts_hour` 18 / 11, `hour` 19 / 12.
- [ ] CB-2 — **Long-form slot, every day.** On a fixed clock, with no slot taken, Mind Patterns'
  next long-form is today at 19:MM when far enough ahead, else tomorrow; with the furthest slot
  taken on day D, the next is D+1 at 19:MM — consecutive uploads fill consecutive days, never two
  on one day, never a skipped day. The same holds for Delta Ledger at 12:MM. Correct across a
  daylight-saving change (19:MM / 12:MM stay local).
- [ ] CB-3 — **Short slot, same day, one hour before.** A Short whose long-form is scheduled on
  day D at 19:MM is scheduled on D at 18:MM (Delta Ledger: 12:MM → 11:MM), the same minute MM. If
  that moment is not at least `PUBLISH_LEAD_MINUTES` ahead when the Short is uploaded (a late
  retry), it takes the next day's Short slot (18:MM of that day) that is.
- [ ] CB-4 — **The Short's slot decides the long-form's day.** A long-form slot is picked only if
  its same-day Short slot is at least `PUBLISH_LEAD_MINUTES` **plus 15 minutes** ahead (review r1,
  L-1: the dashboard button uploads the long-form first, so the Short's own check runs minutes
  later). Example, lead 60, Mind Patterns, no slot taken, today's MM = 30: picked at 16:30 ET →
  today (Short 18:30 is 2 h ahead); picked at 17:15 ET → today (exactly 75 min); picked at 17:16 or
  17:45 ET → tomorrow. A long-form upload that ends within those 15 minutes still leaves its Short
  on the same day, before the long-form.
- [ ] CB-5 — `docs/domain.md` BR-23 states the daily calendars, the same-day Short one hour before
  its long-form and the CB-4 rule; `docs/current-state.md` carries the deploy note.

## Preserved behavior
- [ ] PB-1 — A calendar without `shorts_hour` and with `shorts_offset_days ≥ 1` gives exactly
  today's slots: the mechanism tests that build their own calendars (spec 0015 AC-1/2/3 examples,
  0016 CB-1/CB-2, 0019 minute tests) stay unchanged and green. Tests that pin the *shipped* file
  values superseded above are updated to the new values, never deleted or weakened (rule 5).
- [ ] PB-2 — A channel without `calendar.yaml` keeps the daily slots at its own hour
  (`tests/test_uploader.py` schedule tests unchanged and green).
- [ ] PB-3 — Nothing already on YouTube changes: a video with a stored publish time keeps it, no
  YouTube call is made for it; the next long-form after deploy takes the first daily slot after
  the furthest one already taken. A Short whose long-form is not uploaded is still never sent
  (0015 AC-4).
- [ ] PB-4 — The "Related video" reminder and the `/related-videos` list still wait until **both**
  the Short and its long-form are public (today's query already requires both times passed), so a
  Short public an hour before its long-form is reminded only after the long-form is public.
- [ ] PB-5 — Production limits unchanged: BR-20 (one video in production per channel, at most 2 a
  day to review) and `SCHEDULED_AHEAD_LIMIT` 3 (no new video while 3 long-form videos are
  scheduled ahead — now three days of slots) behave as today (their tests unchanged and green).
  One video a day per channel fits both limits.

## Out of scope
- Spec 0021's window, thresholds or decision rule: untouched; this change must be merged and
  deployed before the window starts, otherwise it is not deployed during the window and a spec
  change to 0021 is proposed instead.
- Re-scheduling videos already on YouTube; more than one long-form or Short a day; other timezones.
- The Claude allowance: one video a day per channel was already the BR-20 production pace.
- Making the uploader automatic (upload stays the owner's dashboard button).
- The Short's "Full video" link during its first hour (review r1, M-1): the Short is public an hour
  before its long-form, so for that hour the link opens a still-private video. Accepted by the
  owner (2026-12-12) as the cost of the Short-first order the owner asked for; written down in BR-23.

## Definition of Done
- [ ] `scripts/check` green
- [ ] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [ ] Criterion ↔ evidence table complete for CB-* **and** PB-* (UI: before/after screenshots, agent-captured, judged at SHIP)
- [ ] Spec moved to `specs/done/` (immutable there)
