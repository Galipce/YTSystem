# Spec 0014 — Format: video length and hooks (first 30 seconds, Shorts' first 2 seconds)

- Status: In progress
- Mode: lite
- Plan: `specs/plans/0014-plan.md`
- Self-critique: done

- Source: owner request, 2026-12-09, after the Mind Patterns channel diagnosis (Studio export
  2026-07-26…2026-12-09); split 2 of 3 — 0013 topic discipline (shipped), 0014 format (length and
  hooks), 0015 publishing calendar and Short → long-form link. Clarify decisions approved by the
  owner on 2026-12-10, every recommendation as proposed. Applies to Mind Patterns and Delta
  Ledger, which the owner will activate together later.

## Intent
Mind Patterns' long-form videos are not watched even when shown: a median of 31 impressions per
video and 10.6 watch hours in four and a half months. Its Shorts keep about 20% of viewers, and
interest has faded since August. Length and opening are asked for only in the prompts and
nothing checks them: scripts landed between 593 and 1,477 words against a 7–9 minute target. The
long-form video also shows a like/subscribe animation 10–18 seconds in, so it asks the viewer for
something before the video has given them a reason to stay. The owner wants every long-form video
to land inside its channel's length range, to deliver on the title's promise in its first 30
seconds, and every Short to open with one concrete hook in its first 2 seconds. The rules apply to
both channels; the numbers are set per channel. Success, judged after the channels are active and
not as acceptance criteria: after 20 long-form videos of the new format, a median of at least 30
views, an average view percentage of at least 35%, and at least 15% of views from browse and
suggested. Not in this spec: the publishing calendar and the Short → long-form link (0015),
thumbnails, Delta Ledger's topic discipline (its own spec, after its diagnosis), and activating
either channel.

## Requirements
1. **Length range per channel.** Each channel has a long-form script length range in words,
   derived from its own measured narration rate:
   - Mind Patterns: 660–940 words (3:30–5:00 at about 188 words a minute). The prompt asks for
     this range; the old 7–9 minute target is removed.
   - Delta Ledger: 1,600–2,300 words (9–13 minutes, unchanged for now). A new range after Delta
     Ledger's diagnosis is a setting change, not a new spec.
   A range belongs to the channel's settings, so the owner can change it without a code change.
2. **Script length is checked before narration.** The word count is the number of
   whitespace-separated words of the long-form script the narration reads — the call-to-action
   line and the Shorts script are not counted. A long-form script outside its channel's range
   is sent back once with the reason (the word count and the range). If the rewrite is still
   outside, the video is rejected and replaced (spec 0011); the history names the count and the
   range. No narration, image or other cost is spent on a script outside the range. A rejection
   here, and every other rejection of this spec, behaves like spec 0011's gate rejections: no
   Telegram message, the reason in the video's history, the replacement started within spec 0011's
   limits.
3. **Narrated length is checked after assembly.** The narrated length is the duration of the
   assembled long-form video (the call-to-action animation is laid over it and adds nothing). A
   long-form video whose length is more than 10% outside its channel's range in time (Mind
   Patterns 3:09–5:30, Delta Ledger 8:06–14:18) does not reach review: it is rejected and
   replaced, and the history names the length and the allowed range. This is the safety net for
   a narration rate that drifts; requirement 2 catches the usual case before any cost.
4. **The first 30 seconds.** In every long-form script, counting the first 75 words as the first
   30 seconds:
   - no greeting or preamble opens it — no phrase of the channel-independent opener list (at
     least: "welcome", "in this video", "in today's video", "today we're going to", "before we
     start", "let's dive in", "hey guys", "make sure to subscribe"), matched case-insensitively,
     anywhere in the first 75 words;
   - the first sentence has at most 20 words — a sentence ends at ".", "?" or "!" followed by a
     space and a capital letter, or by the end of the text; an abbreviation ("U.S.", "Dr.") or a
     decimal number ("$1.2 billion") does not end it;
   - the video's subject is named: on Mind Patterns the concept's name or a listed alias (the
     spec 0013 matching: case ignored, one leading "The" allowed); on Delta Ledger the main actor
     of the video's anchor — the one company, organization or person its claim is about, which
     every Delta Ledger idea must record as a short name. An idea without one leaves nothing to
     name, so its script breaks this rule (rewrite, then rejection); there is no separate refusal.
   Delta Ledger's "concede, then doubt" opening stays; it only has to meet these rules. A script
   that breaks one is sent back once with the reason, together with any length reason, in the
   same rewrite (requirement 2); still breaking → rejected and replaced.
5. **No call to action in the first 30 seconds.** The long-form like/subscribe animation starts at
   40% of the narrated length instead of 10 seconds in; the one at the end of the video stays. It
   never starts before 30 seconds.
6. **The Shorts' first 2 seconds.** In every Short's script:
   - the first spoken sentence has at most 8 words;
   - it does not open with a filler of the Shorts opener list (at least: "did you know", "here's
     why", "let me tell you", "have you ever wondered", "in this short"), case-insensitively;
   - the on-screen text shown from the first frame is that first sentence (today it is the
     title).
   A break is sent back in the same single rewrite as requirements 2 and 4; still breaking →
   rejected and replaced. The Short's title still may not copy the long-form title (unchanged).
7. **Only new scripts are judged.** Every script written after deploy is marked as written under
   these rules; a script without the mark (written before deploy) is never checked against them,
   and its video goes on as before. The decision rests on the mark, not on a time comparison. The checks cost no Claude request; a failing
   script costs at most one rewrite request.

## User experience
none — no user interface. The owner sees the effect in the review queue (shorter videos, their
openings, the Shorts' on-screen text) and in each rejected video's history (the reason).

## Constraints & out of scope
- Sensitive area: Policy guardrails & quality gates (`docs/domain.md`) — this spec only adds
  checks; no existing gate, threshold or rule is loosened. The VidPulse hook-score floor stays as
  it is.
- Claude allowance: the checks are code (no request); one rewrite at most per video for any mix of
  length, opening and Shorts breaks.
- Delta Ledger is still a placeholder channel; its rules ship now and take effect when it is
  activated.
- Out of scope: publish days and the Short → long-form link (0015); thumbnails; Delta Ledger's
  topic discipline; scene count and visuals; the Shorts' length; videos already scripted; making
  old videos private; activating a channel.
- Split: 0013 → 0014 → 0015, proposed and approved by the owner on 2026-12-09; length and hooks
  kept as one spec — one format change, judged by the same retention numbers.

## Acceptance criteria
- [ ] AC-1 — A Mind Patterns long-form script of 659 or 941 words is sent back once with its word
  count and the range; 660 and 940 words pass; a rewrite still outside the range rejects the video
  and starts a replacement, with no further Claude request and no narration.
- [ ] AC-2 — The same holds for Delta Ledger at 1,599 / 1,600 / 2,300 / 2,301 words; changing a
  channel's range in its settings changes the check without a code change.
- [ ] AC-3 — A Mind Patterns video narrated at 3:08 or 5:31 is rejected after assembly and does
  not reach review; 3:09 and 5:30 pass. Delta Ledger: 8:05 and 14:19 rejected, 8:06 and 14:18
  pass. The history names the length and the range.
- [ ] AC-4 — A long-form script with an opener-list phrase in its first 75 words (any case) breaks
  the rules; the same phrase after word 75 does not.
- [ ] AC-5 — A first sentence of 21 words breaks the rules; 20 words passes.
- [ ] AC-6 — A Mind Patterns script that names its concept (or an alias, any case, with or without
  a leading "The") in the first 75 words passes; one that names it only later breaks. A Delta
  Ledger script that names its anchor's main actor in the first 75 words passes; one that does not
  breaks.
- [ ] AC-7 — Every break of AC-4 to AC-6 and AC-8, and a length break, together cost one rewrite
  request at most; a script still breaking after it is rejected and replaced, and the history
  names every rule it broke.
- [ ] AC-8 — A Short whose first sentence has 9 words, or opens with a Shorts opener-list phrase,
  breaks the rules; 8 words without one passes; the rendered Short shows its first sentence as the
  on-screen text from the first frame.
- [ ] AC-9 — In a rendered long-form video the like/subscribe animation starts at 40% of the
  narrated length (a 4:00 video at 1:36) and never before 0:30; the end-of-video one is unchanged.
- [ ] AC-10 — A video whose script was written before deploy is not checked against these rules
  and goes on as before.

## Definition of Done
- [ ] Every acceptance criterion mapped to proof (test or reproducible observation)
- [ ] `scripts/check` green
- [ ] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [ ] Docs / ADRs updated if behavior or architecture changed
- [ ] Spec moved to `specs/done/` (it becomes immutable there)

## Scorecard (fill at ship — honest numbers make the process improvable)
| Metric | Value |
|---|---|
| Spec revisions | 0 (no change after approval) |
| Fix rounds | 2 (fix-1 from review round 1; fix-2 from VERIFY, test only) |
| Review findings: real / noise / deferred | 6 / 3 / 2 (review 1: L-1, L-2, L-3, I-1 real, I-2, I-3 noise; review 2: Info-3 real, Info-2 noise, Info-1 → B-24; VERIFY: F-1 real, F-2 → B-25) |
| Regressions introduced | 0 known |
| Bugs escaped to production | 0 so far (not deployed at ship) |
