# Spec 0028 — Story Diamond: every script carries value, emotion, curiosity and proof (mini)

- Status: In progress
- Mode: lite
- Plan: `specs/plans/0028-plan.md`
- Self-critique: done
- Sensitive area: none
- Source: owner, chat 2026-12-24 ("let's write our channels' scripts by this system"; window decision: "do it now, restart the measurement")
- Supersedes: 0024/Requirement 1 for the window's dates only (one more restart, same rules)

## Intent
Both channels' scripts are written against Kane Kallaway's Story Diamond: a script holds its viewer
when it carries four things - value (something new and usable), emotion (the viewer feels the cost,
not only hears its name), curiosity (a contrast set up early and held) and proof (something concrete
that earns the ending). The writer names the sentence that carries each corner, and the video's
history shows it. The framework was made for short selling videos; here it serves watch time, so
there is no hard sell, and proof means the sources a script already must name - never an invented
number, result or testimony. The format changes, so the measurement window restarts (owner,
2026-12-24).

## Changed behavior
- [ ] CB-1 — Both channels' script instructions define the four corners in the channel's own terms:
  emotion on Delta Ledger is what the gap between claim and record costs the viewer or the people it
  affects; proof is a named source; curiosity is set up in the first 75 words and closed before the
  end; emotion and proof come before the closing line.
- [ ] CB-2 — The instructions forbid inventing a figure, result, quote or testimony to fill a corner,
  and say the corners are never named or announced in the narration.
- [ ] CB-3 — The answer names, for each corner, the sentence of the script that carries it, copied
  word for word.
- [ ] CB-4 — Code checks the four sentences without a Claude request: each is in the script, and
  curiosity begins within the first 75 words. The script's history line says what holds and what
  does not, corner by corner.
- [ ] CB-5 — A missing corner alone never causes a rewrite or a rejection. When a rewrite happens for
  another reason, the request also lists the missing corners.
- [ ] CB-6 — On deploy the measurement window restarts on the first Monday after the deploy day
  (Europe/Istanbul) for eight weeks, and the scorecard states this restart and its reason.

## Preserved behavior
- [ ] PB-1 — Every existing format check, the one-rewrite limit and rejection work as before
  (specs 0014, 0017, 0024, 0027).
- [ ] PB-2 — A script costs no more Claude requests than before.
- [ ] PB-3 — Thresholds, decision rule, judged-video definition and scorecards already sent stay as
  they are (spec 0021).
- [ ] PB-4 — The episode structures (spec 0019) still decide the order of a script; the corners do not
  impose one skeleton on every video.

## Out of scope
- A 0-3 score per corner: a model scoring its own text is not evidence, and a second request per
  script would spend the daily allowance.
- Rejecting on a missing corner: decide after the window, from retention data.
- Showing the corners on the review card (the video's history shows them).
- The owner's Downloads copy of the skill: the idea is used, its text is not copied into the repo.

## Definition of Done
- [ ] `scripts/check` green
- [ ] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [ ] Criterion ↔ evidence table complete for CB-* **and** PB-*
- [ ] Spec moved to `specs/done/` (immutable there)
