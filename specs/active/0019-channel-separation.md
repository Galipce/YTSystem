# Spec 0019 — Channel separation: each channel its own voice, look, structure and schedule

- Status: Draft
- Mode: lite
- Plan: `specs/plans/0019-plan.md`
- Self-critique: pending

## Intent
The owner runs Mind Patterns and Delta Ledger from one server, one pipeline and one template. Research
on 2026-12-11 (a Gemini report checked by two independent critics) found the biggest risk to the
business is not a single rejected video but losing every channel at once: YouTube groups channels
that share an origin script and a machine-like publishing rhythm, and a channel terminated for spam
takes all of its owner's channels with it (YouTube Help, answer 2802168). Its monetization policy
also names "image slideshows, templated storylines" and "AI-generated content made with generic or
unoriginal templates" as not monetizable, judged on the channel as a whole (answer 1311392).
Success: a viewer or a reviewer looking at the two channels side by side sees two different
productions — a different voice (Mind Patterns in the owner's own cloned voice), a different
thumbnail and on-screen look, episodes that do not follow one fixed skeleton, and publishing times
that are not the same clockwork — and the channel audit says so. Not done here: a new channel (the
owner decided "not now"), the 8-week distribution measurement, and any change to videos already
published or waiting in review.

## Requirements
1. **Voice: a desk test first.** Before any channel changes voice, two or three voice-cloning models
   are tried on the home server: each one's licence must allow narration on a monetized YouTube
   channel, it must run without a GPU and without any paid or outside service, and it narrates the
   same passage from the owner's recording. The owner listens to the samples and picks one, or none.
   The test's result — models, licences, narration time, the owner's choice — is written down.
2. **Voice: each channel its own.** [NEEDS CLARIFICATION: Which channel narrates in the owner's cloned voice — Mind Patterns only, Delta Ledger only, or both with two different settings? Recommendation: Mind Patterns only; Delta Ledger keeps its own stock voice (am_michael), so the two channels never sound alike.]
   No two channels ever share a narration voice. If the owner picks no model in the desk test, the
   channels keep today's voices and the rest of this spec still applies.
3. **Voice: when the cloned voice fails.** [NEEDS CLARIFICATION: When narration in the cloned voice fails (model error, too slow), what happens to that video? Recommendation: the video fails with a named reason and is replaced as any failed video is today (spec 0011), and the owner gets one Telegram message — never a silent switch to a stock voice, which would make the channel's voice change at random.]
4. **Voice: the owner's recording stays private.** The owner's voice recording and anything derived
   from it (a voice profile or model) are personal data: they never enter the repository (which is
   public), are never sent to an outside service, and live only on the home server.
5. **Look: each channel its own.** Each channel's thumbnails follow its own visual system (colours,
   layout, type), and each channel's videos have their own on-screen style (subtitle look, the
   subscribe reminder clip, the end of the video). No two channels share a thumbnail system or an
   on-screen style. What a channel's look is, is set per channel without a code change.
   [NEEDS CLARIFICATION: Do Shorts follow their channel's look too? Recommendation: yes — a Short takes its channel's on-screen style and thumbnail system; the structure rule (requirement 6) applies to long-form only, since a Short is cut from its long-form video.]
   [NEEDS CLARIFICATION: Who designs each channel's new look and structures, and who approves them? Recommendation: the plan proposes them; the owner approves rendered samples (one thumbnail and a short clip per channel, one script outline per structure) before the deploy — the samples are the design reference.]
6. **Structure: no single skeleton.** Each channel has its own set of episode structures (how a
   script opens, develops and closes). [NEEDS CLARIFICATION: How many structures per channel, and how often may one repeat? Recommendation: at least 4 per channel; the same structure is never used by two consecutive long-form videos of a channel; the two channels share no structure.]
   The structure a video used is recorded with it, and every existing script rule (length, opening,
   sources, titles — specs 0013, 0014, 0017) still holds for every structure.
7. **Schedule: not the same clockwork.** [NEEDS CLARIFICATION: What publishing times should the channels use? Recommendation: the channels publish at different hours (Mind Patterns keeps 19:00 New York; Delta Ledger moves to a different hour the owner picks), and each slot's minute varies within a window (e.g. 0-45 minutes past the hour) instead of always :00.]
   The publishing days, the Short-the-day-after rule (spec 0015) and the lead time before a slot
   (spec 0016) are unchanged.
8. **Visible human authorship.** [NEEDS CLARIFICATION: Should the owner be able to add a short personal note to a video at review that appears in its description? Recommendation: yes, optional — an empty note changes nothing; a filled note is checked by the existing metadata validation (spec 0008) like every other description line.]
9. **Audit.** The channel audit reports, for every pair of channels, whether they share a narration
   voice, a thumbnail system, an on-screen style, an episode structure or a publishing hour; any
   shared element is an `attention` line.
10. **Nothing published changes.** Videos already published, scheduled, approved or waiting in review
    keep their voice, look and metadata; the changes apply to videos whose production starts after
    the deploy.

## User experience
none — no user interface, except: the owner listens to desk-test samples (files on the server), and
[NEEDS CLARIFICATION: if requirement 8 is kept, the note field on the review screen — where it sits and how long it may be. Recommendation: one optional field under the description on the review card, at most 200 characters.]

## Constraints & out of scope
- Zero cost: no paid model, no outside voice service, no new account. Policy outranks everything:
  every upload still declares altered or synthetic content (spec 0006) — a cloned voice is synthetic.
- The home server has no GPU (Ryzen 3 3200U, 5.2 GB RAM). [NEEDS CLARIFICATION: What is the longest acceptable narration time for one long-form video in the cloned voice? Recommendation: 45 minutes for a 5-minute Mind Patterns script; a model slower than that fails the desk test.]
- Licences: a model whose weights forbid commercial use (e.g. XTTS-v2, F5-TTS weights) is never a
  candidate (backlog B-12).
- Out of scope: a new channel (owner, 2026-12-11: not now); the 8-week distribution measurement;
  changing a channel's niche, topics or length ranges; re-rendering or editing anything already
  published; signing in to or changing YouTube settings by hand.
- Sensitive area: none expected — the upload, its synthetic-media flag and every quality gate stay
  as they are. [NEEDS CLARIFICATION: Confirm that no quality gate (originality, VidPulse, metadata validation) changes here; if the plan finds one must, the spec is re-opened as Sensitive area: Policy guardrails & quality gates.]
- Split: [NEEDS CLARIFICATION: Keep as one spec, or split? Recommendation: split into 0019 — separation of look, structure, schedule and audit (requirements 5-10), and 0020 — the owner's cloned voice (requirements 1-4), 0020 starting with the desk test; the voice depends on a test whose outcome is open, and the separation should not wait for it.]

## Acceptance criteria
- [ ] AC-1 — The desk-test record names at least two candidate models, each with its licence and
  why it allows a monetized channel, its narration time on the home server for the same passage,
  and the owner's choice (a model or none). (observation)
- [ ] AC-2 — After the deploy, a new video of the channel chosen in requirement 2 is narrated in the
  owner's cloned voice; the other channel's new video is narrated in its own, different voice;
  channel setup refuses a configuration where two channels share a voice.
- [ ] AC-3 — When cloned-voice narration fails, the video fails with a named reason, is replaced per
  spec 0011, and one Telegram message is sent; no video of that channel is narrated in another voice.
- [ ] AC-4 — No file in the repository holds the owner's recording or anything derived from it, and
  narration in the cloned voice makes no request outside the home server.
- [ ] AC-5 — A new thumbnail of each channel follows that channel's own visual system; the two
  channels' systems differ in colours and layout; a channel's system is changed by editing its own
  settings, without a code change.
- [ ] AC-6 — A new video of each channel shows that channel's own on-screen style (subtitle look,
  subscribe reminder, ending); the two channels' styles differ.
- [ ] AC-7 — Across consecutive long-form videos of one channel, the recorded structure never repeats
  back to back; each channel has at least the agreed number of structures; the two channels share
  none; every script still passes the existing script rules.
- [ ] AC-8 — The two channels' publishing slots fall at different hours, slot minutes vary within the
  agreed window, and the days, the Short-the-day-after rule and the lead time are unchanged.
- [ ] AC-9 — With the optional note filled at review, the uploaded description carries it and it
  passes metadata validation; with it empty, the description is unchanged.
- [ ] AC-10 — The channel audit prints an `attention` line for each element two channels share
  (voice, thumbnail system, on-screen style, structure, publishing hour) and none when they share
  nothing.
- [ ] AC-11 — Videos published, scheduled, approved or in review before the deploy keep their voice,
  look and metadata.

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
