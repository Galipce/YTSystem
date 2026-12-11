# Spec 0019 — Channel separation: each channel its own look, structure and schedule

- Status: In progress
- Mode: lite
- Plan: `specs/plans/0019-plan.md`
- Self-critique: done

## Intent
The owner runs Mind Patterns and Delta Ledger from one server, one pipeline and one template. Research
on 2026-12-11 (a Gemini report checked by two independent critics) found the biggest risk to the
business is not a single rejected video but losing every channel at once: YouTube groups channels
that share an origin script and a machine-like publishing rhythm, and a channel terminated for spam
takes all of its owner's channels with it (YouTube Help, answer 2802168). Its monetization policy
also names "image slideshows, templated storylines" and "AI-generated content made with generic or
unoriginal templates" as not monetizable, judged on the channel as a whole (answer 1311392).
Today both channels share one thumbnail system (the same red "verdict split"), one subtitle look,
one subscribe-reminder clip and the same publishing hour (19:00 New York). Success: a viewer or a
reviewer looking at the two channels side by side sees two different productions — a different
thumbnail and on-screen look, episodes that do not follow one fixed skeleton, publishing times that
are not the same clockwork, and an optional note in the owner's own words — and the channel audit
says so. Not done here: the owner's cloned voice (spec 0020, which follows this one), a new channel
(the owner decided "not now"), the 8-week distribution measurement, and any change to videos
already published or waiting in review.

## Requirements
1. **Look: each channel its own.** Each channel's thumbnails follow its own visual system (colours,
   layout, type), and each channel's videos have their own on-screen style (subtitle look, the
   subscribe reminder clip, the end of the video). No two channels share a thumbnail system or an
   on-screen style. A channel's look is set in that channel's own settings, without a code change.
   A Short takes its channel's on-screen style; it has no custom thumbnail (YouTube picks its frame; plan R-2).
   Exception (owner, 2026-12-11, at the sample review): both channels keep the same animated subscribe
   reminder clip; the audit reports it as a shared element (plan A-3).
2. **Look and structures: approved before they go live.** The plan proposes each channel's look and
   structures; before the deploy the owner approves rendered samples — one thumbnail and one short
   clip per channel, one script outline per structure. The approved samples are the design reference.
3. **Structure: no single skeleton.** Each channel has its own set of at least 4 episode structures
   (how a long-form script opens, develops and closes). The same structure is never used by two
   consecutive long-form videos of a channel, and the two channels share no structure. The
   structure a video used is recorded with it. Every existing script rule (length, opening, sources,
   titles — specs 0013, 0014, 0017) still holds for every structure. Shorts are cut from their
   long-form video and have no structure rule of their own.
4. **Schedule: not the same clockwork.** Mind Patterns keeps its long-form slots at 19:00 New York;
   Delta Ledger moves to 12:00 New York (owner, 2026-12-11). Each slot's minute varies within 0-45
   minutes past the hour instead of always :00. The publishing days, the Short-the-day-after rule
   (spec 0015) and the lead time before a slot (spec 0016) are unchanged.
5. **The owner's note.** At review, the owner may add an optional note of at most 200 characters,
   in a field under the description on the review card. A filled note appears in the uploaded long-form
   description (not a Short's) and is checked by the existing metadata validation (spec 0008) like every other
   description line; an empty note changes nothing.
6. **Audit.** The channel audit reports, for every pair of channels, whether they share a narration
   voice, a thumbnail system, an on-screen style, an episode structure or a publishing hour; any
   shared element is an `attention` line.
7. **Nothing already made changes.** Videos published, scheduled, approved or waiting in review keep
   their look and metadata; published and scheduled videos keep their publish time. A video
   approved or waiting in review at the deploy takes the next slot of its channel's new calendar
   when it is uploaded (plan A-5). The other changes apply to videos whose production starts after
   the deploy.

## User experience
The review card gains one optional field, "Note (optional, max 200 characters)", under the
description.
- States: empty (default; the description is unchanged); filled within the limit (saved with the
  video, shown back on the card); over 200 characters (refused with the limit named, nothing saved);
  a note metadata validation blocks (the card shows the blocking reason, as for any description line).
- Design reference: none — the flow above is the design; the visual samples of requirement 2 are
  the reference for the channels' look.
- Accessibility: the field has a visible label and is reachable by keyboard in the card's tab order.

## Constraints & out of scope
- Zero cost: no paid design or AI service; looks and clips are made with the tools already on the
  server. Policy outranks everything: every upload still declares altered or synthetic content
  (spec 0006).
- Sensitive area: none — the upload, its synthetic-media flag and every quality gate (originality,
  VidPulse, metadata validation) stay as they are; if the plan finds one must change, this spec is
  re-opened as Sensitive area: Policy guardrails & quality gates.
- Out of scope: the owner's cloned voice (spec 0020); a new channel (owner, 2026-12-11: not now);
  the 8-week distribution measurement; changing a channel's niche, topics or length ranges;
  re-rendering or editing anything already made; changing YouTube channel settings by hand.
- Split: proposed 0019 (look, structure, schedule, note, audit) and 0020 (the owner's cloned voice,
  starting with a desk test); split accepted — Galip Badem, 2026-12-11, the voice depends on a test
  whose outcome is open and the separation should not wait for it.

## Acceptance criteria
- [x] AC-1 — The owner's approval of the rendered samples (one thumbnail and one clip per channel,
  one outline per structure) is recorded before the deploy. (observation)
- [x] AC-2 — A new long-form thumbnail of each channel follows that channel's own visual
  system; the two systems differ in colours and layout; editing a channel's own settings changes its
  thumbnails without a code change.
- [x] AC-3 — A new video of each channel, long-form and Short, shows that channel's own on-screen
  style (subtitle look, subscribe reminder, ending); the two channels' styles differ.
- [x] AC-4 — Each channel has at least 4 structures and the two channels share none; across
  consecutive long-form videos of one channel the recorded structure never repeats back to back; a
  script written in any structure still passes the existing script rules.
- [x] AC-5 — Mind Patterns' long-form slots fall at 19:00-19:45 New York and Delta Ledger's at
  12:00-12:45 New York; the minute varies between slots; the days, the Short-the-day-after rule and
  the lead time are unchanged.
- [x] AC-6 — A note filled at review appears in the uploaded long-form description (a Short's description is unchanged; plan R-3) and passes metadata
  validation; an empty note leaves the description unchanged; a note over 200 characters is refused
  with the limit named and nothing is saved; a note validation blocks shows its reason on the card.
- [x] AC-7 — The channel audit prints an `attention` line for each element two channels share
  (voice, thumbnail system, on-screen style, structure, publishing hour) and none when they share
  nothing.
- [x] AC-8 — Videos published, scheduled, approved or in review before the deploy keep their look
  and metadata; published and scheduled videos keep their publish time; an approved or in-review
  video takes the next slot of the new calendar when it is uploaded (plan A-5).

## Definition of Done
- [x] Every acceptance criterion mapped to proof (test or reproducible observation)
- [x] `scripts/check` green
- [x] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [x] Docs / ADRs updated if behavior or architecture changed
- [x] Spec moved to `specs/done/` (it becomes immutable there)

## Scorecard (fill at ship — honest numbers make the process improvable)
| Metric | Value |
|---|---|
| Spec revisions | 2 after approval (plan gate: R-2/R-3 wording; build: A-5 requirement 7 and AC-8 at review triage) |
| Fix rounds | 2 (fix-1: review round 1; fix-2: VERIFY gap G-1) |
| Review findings: real / noise / deferred | 9 / 3 / 1 (review 1: M-1, L-1..L-3, I-1..I-3 real; review 2: L-1, I-2 noise, I-1 deferred B-30; VERIFY: G-1, G-2 real, label wording noise) |
| Regressions introduced | 0 known |
| Bugs escaped to production | 0 so far (not deployed yet) |
