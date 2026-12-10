# Spec 0016 — Lead time before a publish slot (mini)

- Status: In progress
- Mode: lite
- Plan: `specs/plans/0016-plan.md`
- Self-critique: done
- Source: B-26
- Design: none — no user interface
- Supersedes: 0015/AC-3 (a late Short takes the next Short day "after now"; now: at least the lead time after now) and 0015 requirements 2–3 ("strictly after the current moment")

## Intent
The uploader picks a publish slot that only has to be later than the moment of the upload. When
the owner presses Upload a few minutes before a slot, the video takes that slot. If the upload to
YouTube finishes after the slot time, YouTube publishes it at once and the schedule is lost. Since
spec 0015 the calendar is live and every upload is a manual click, so this can now happen on any
evening. Every slot the uploader picks must now be at least a set lead time after the moment it
is picked: one hour unless the owner changes the setting.

## Changed behavior
- [ ] CB-1 — Calendar long-form slot (Mind Patterns, no slot taken yet): picked at Monday 18:00:00 ET → Monday 19:00 ET (exactly the lead time: accepted); picked at Monday 18:00:01 ET → Wednesday 19:00 ET.
- [ ] CB-2 — Calendar Short slot: its long-form on Wednesday 19:00 ET; the Short picked at Thursday 18:00:00 ET → Thursday 19:00 ET; picked at Thursday 18:00:01 ET → Saturday 19:00 ET (the next Short day at least the lead time ahead).
- [ ] CB-3 — Daily slots, a channel without a calendar (Delta Ledger, 07:00 ET), long-form and Short alike, no slot taken yet: picked at 06:00:00 ET → 07:00 ET the same day; picked at 06:00:01 ET → 07:00 ET the next day. With a slot already taken that is less than the lead time ahead, the next day is taken the same way.
- [ ] CB-4 — The lead time is a setting in minutes, default 60, from 0 to 1440 (one day). 0 gives today's rule (strictly after now). A value below 0 or above 1440, or one that is not a whole number, stops the services at startup with a message that names the setting.

No message is sent when the lead time skips a slot. The publish time the uploader picks is
already written to the video's history and shown on the dashboard (self-critique G-2, owner
2026-12-10). One hour also covers the upload itself, which takes minutes for videos of 3.5–13
minutes. If it ever falls short, the owner raises the setting; no code changes (G-3).

## Preserved behavior
- [ ] PB-1 — Every example of spec 0015 AC-1, AC-2 and AC-3 gives the same slot as before, because each lies more than an hour ahead. Their tests stay unchanged and green.
- [ ] PB-2 — The daily schedule tests of the uploader (`tests/test_uploader.py`) stay unchanged and green. That covers one slot per day after the furthest slot already taken, each channel at its own hour, and the fallback hour.
- [ ] PB-3 — Nothing already on YouTube changes. A video with a stored publish time keeps it, and the change makes no YouTube call. Each upload still makes exactly one YouTube call, carrying the picked slot as its publish time.

## Out of scope
- Re-checking the slot after the upload finishes, or moving a video that YouTube already published early.
- A lead time per channel or per kind (long-form, Short).
- Any change to the calendar days, the hours, the Short offset or the production limit (spec 0015).
- The "upload a Short before its long-form" rule (spec 0015, requirement 3).

Sensitive area: YouTube credentials & upload (`services/uploader/`, publish times).

## Definition of Done
- [ ] `scripts/check` green
- [ ] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [ ] Criterion ↔ evidence table complete for CB-* **and** PB-* (UI: before/after screenshots, agent-captured, judged at SHIP)
- [ ] Spec moved to `specs/done/` (immutable there)
