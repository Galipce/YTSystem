# Spec 0025 — One thumbnail per video, five designs in rotation (mini)

- Status: In progress
- Mode: lite
- Plan: `specs/plans/0025-plan.md`
- Self-critique: done
- Sensitive area: none
- Source: owner request 2026-12-17 (chat) — "stop making three thumbnails; make one and use it; rotate 4-5 designs per channel, no picking by me, no extra cost; later see which design is watched more"
- Design: the owner-approved rendered samples (CB-6), recorded in the plan before the deploy
- Supersedes: 0023/AC-2, 0023/AC-3 (the "card still shows three" part), 0023/AC-8

## Intent
Spec 0023 makes three thumbnail variants for every new long-form video and the owner picks one at
review. The owner no longer wants to pick: every new long-form video gets one thumbnail, used as is.
Each channel keeps its three 0023 designs and gains two new, deliberately different experimental
designs in its own look; the five designs take turns video by video, so that after about a month the
views per design can be compared. Image spend must not rise — it falls, since at most one focal image
is made per video.

## Changed behavior
- [ ] CB-1 — A new long-form video with a thumbnail concept gets exactly one 1280×720 thumbnail, and
  that thumbnail is the one uploaded; nothing is drawn in the bottom-right duration area.
- [ ] CB-2 — Each channel has five designs in a fixed order: its three 0023 designs (1-3) unchanged,
  then two experimental ones (4-5). Mind Patterns: 4 "big word" — no focal image, the hook's accent
  word fills most of the frame on the channel's flat colour with one small symbolic shape; 5 "full
  illustration" — the focal illustration fills the frame with no text. Delta Ledger: 4 "big number" —
  a number from the script fills most of the frame beside a small editorial image and a one-word label;
  5 "before / after" — the frame split in two with an arrow, a faded grey claim half and an accent-
  coloured reality half, 1-2 words on each. Both channels keep their own font, palette and image style.
- [ ] CB-3 — Per channel, consecutive new long-form videos take the rotation slots in order
  1→2→3→4→5→1; the next slot follows the channel's last slot, even when that video fell back to
  another design (CB-4), and a restart, a failed run or the other channel does not reset or skip
  the order. Both the slot and the design actually used are recorded with the video.
  (Amended 2026-12-17, owner: slot-based order, plan 0025 R-1.)
- [ ] CB-4 — A design that cannot be made for a video falls back without stopping production, and the
  design actually used is the one recorded: "big number" with no honest number in the script uses
  design 1; "full illustration" with no focal image (image service failure, refusal, cap reached) uses
  design 1's fallback composition with the hook; any other design with no focal image uses its own
  fallback composition as in 0023.
- [ ] CB-5 — The review card shows the one thumbnail without a selector, marked "fallback" when it is
  one, with its design name, and it downloads at full size.
- [ ] CB-6 — The owner's approval of rendered samples (three topics × the two experimental designs
  per channel) is recorded before the deploy.

## Preserved behavior
- [ ] PB-1 — Every number and proper name on the thumbnail appears verbatim in the video's script; a
  real person appears only in a licensed photo with its credit in the description; no generated
  likeness of a real person, no company logo; Mind Patterns is never a photograph (0023 AC-3/4/5).
- [ ] PB-2 — Image-model spend stays under the US$10 monthly cap, shown with the existing spend
  figures; a reached cap sends one owner message per day and production continues (0023 AC-6/7).
- [ ] PB-3 — A video that already has three variants (in review, approved, scheduled or published)
  keeps them, its selector and its selected thumbnail; a video made before 0023 keeps its one
  thumbnail; a Short gets no custom thumbnail (0023 AC-9/10).
- [ ] PB-4 — Thumbnail generation still happens once per video at the same point in production and
  metadata generation still follows it.

## Out of scope
- The per-design views comparison report — a separate small spec after about 30 days of data
  (≈6 videos per design per channel); topic mix will blur it, which that report must say.
- Changing the three existing 0023 designs, the idea's thumbnail concept, the hook rules or the
  image model.
- Thumbnails for videos already on YouTube; YouTube Test & Compare (by hand, unchanged).
- Shorts.

## Definition of Done
- [ ] `scripts/check` green
- [ ] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [ ] Criterion ↔ evidence table complete for CB-* **and** PB-* (UI: before/after screenshots, agent-captured, judged at SHIP)
- [ ] Spec moved to `specs/done/` (immutable there)
