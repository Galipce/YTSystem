# Spec 0012 — One button uploads the long-form video and its Short (mini)

- Status: Shipped
- Mode: lite
- Plan: `specs/plans/0012-plan.md`
- Self-critique: done
- Source: owner request, 2026-12-09 (chat, after uploading video 6d32b9b9 with two separate clicks);
  triage CHANGE, owner approved 2026-12-09
- Design: none — the existing video page, one button in place of two
- Supersedes: —

## Intent
On the video page the owner uploads a finished video with two clicks: "Upload long-form to YouTube",
then "Upload Shorts to YouTube". Every video is published as both, so the owner wants one button
that uploads both, and one result message that says what happened to each.

## Changed behavior
- [x] CB-1 — On the video page, a video with a long-form cut and/or a Shorts cut that is not yet on
  YouTube shows exactly one upload button ("Upload to YouTube"); the two separate upload buttons are
  gone from the page.
- [x] CB-2 — Clicking it uploads the long-form cut first, then the Shorts cut, each through the
  existing uploader primitives (`upload_video_by_id`, `upload_shorts_by_id`) — same privacy,
  scheduled publish slot, metadata check, thumbnail, translations and playlist as today.
- [x] CB-3 — A cut that is already on YouTube (its YouTube id is set) or does not exist (no file
  path) is skipped; only the missing one is uploaded. Clicking the button twice never uploads a cut
  twice.
- [x] CB-4 — If the long-form upload fails, the Shorts cut is not attempted; the page shows the
  failure. Pressing the button again then uploads only what is still missing (CB-3).
  Rationale: a failure here is usually a metadata block or a YouTube/token error, which would hit the
  Short as well; the owner retries once instead of ending with half of a pair to reconcile.
- [x] CB-5 — After the click the page shows one message naming each cut's outcome: its YouTube id
  when uploaded, "already on YouTube" or "no cut" when skipped, or the error when it failed.

## Preserved behavior
- [x] PB-1 — Spec 0001/AC-2: the new upload action, like every state-changing action, is refused
  without valid dashboard credentials and then uploads nothing.
- [x] PB-2 — A cut already on YouTube still shows its "✓ … on YouTube" link and its "goes public …"
  time, as today; when both cuts are on YouTube no upload button is shown.
- [x] PB-3 — The existing `POST /videos/{id}/upload` and `POST /videos/{id}/upload-shorts` routes
  keep working unchanged (same guards and messages); only their buttons leave the page.
- [x] PB-4 — The uploader primitives and the scheduled uploader job are not changed: uploads stay
  private with a scheduled publish time and the synthetic-media disclosure.

## Out of scope
- Uploading from the review page or automatically on approval (the uploader service stays stopped).
- Any change to publish times, metadata, or the uploader itself.
- Removing the two old routes (kept as a fallback; a later cleanup can drop them).

## Definition of Done
- [x] `scripts/check` green
- [x] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [x] Criterion ↔ evidence table complete for CB-* **and** PB-* (UI: before/after screenshots, agent-captured, judged at SHIP)
- [x] Spec moved to `specs/done/` (immutable there)
