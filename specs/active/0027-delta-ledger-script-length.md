# Spec 0027 — Delta Ledger script length: at least 8 minutes, rewrites build on the draft (mini)

- Status: In progress
- Mode: lite
- Plan: `specs/plans/0027-plan.md`
- Self-critique: done
- Sensitive area: none
- Source: owner, chat 2026-12-24 ("fix this bug first"; "set a minimum length for the videos, like 8 minutes, and write to it")
- Supersedes: 0014/AC-1 for Delta Ledger's word range only (1,600-2,300 → 1,300-2,300); 0010/CB-3 for its "no other caller" part only (script_gen may now ask for a longer limit too)

## Intent
From 2026-12-12 to 2026-12-24 about 65 Delta Ledger scripts were rejected for being under 1,600
words and only 12 passed, which used up the daily Claude allowance on 21-24 December. The one
rewrite never saw the rejected draft, so the model wrote a new script from nothing, short again.
In the ten days to 2026-12-24, 67 of 114 script jobs also died on a time limit (120 s a request,
300 s a job), each spending requests of the same allowance. The rewrite now builds on the draft, and the minimum becomes what the owner wants: 8 minutes.
The channel's voice reads 145-159 words a minute (13 videos, 2026-12-11 to 2026-12-23), so 1,300
words last over 8 minutes even at the fastest.

## Changed behavior
- [ ] CB-1 — The rewrite request carries the whole previous answer (script, Shorts segment,
  closing line, sources) and asks for every field back in full, on both channels.
- [ ] CB-2 — When the previous script was under the channel's minimum, the rewrite request says how
  many words it has, how many are missing at least, and how many to add to reach the target (the
  minimum where the channel has no target); for any other break it does not ask for more words.
- [ ] CB-3 — Delta Ledger accepts scripts of 1,300 to 2,300 words; 1,299 and 2,301 are sent back.
- [ ] CB-4 — The first request for a Delta Ledger script names the range and a length to aim for
  (1,800 words), read from `config/channels/delta_ledger/format.yaml`.
- [ ] CB-5 — Delta Ledger's minimum word count lasts at least 8 minutes at the fastest measured
  voice (159 words a minute).
- [ ] CB-6 — Every script request (draft and rewrite, both channels) may run up to 360 seconds.
- [ ] CB-7 — The script job outlives a draft and a rewrite with two attempts each at that limit, and
  the worker writes one script at a time, so no second job claims a video still being written.

## Preserved behavior
- [ ] PB-1 — One rewrite at most; a second miss rejects and replaces the video (spec 0014, 0011).
- [ ] PB-2 — Mind Patterns keeps 660-940 words, 3:30-5:00, and its first request is unchanged (no
  target).
- [ ] PB-3 — The assembled-video length check is unchanged: Delta Ledger 8:06-14:18, Mind Patterns
  3:09-5:30.
- [ ] PB-5 — No service other than asset_gen and script_gen asks Claude for a longer time limit.
- [ ] PB-4 — Every break is still listed together in the one rewrite (spec 0014, AC-7).

## Out of scope
- Mind Patterns at 8 minutes: its short format is deliberate (spec 0014).
- The Story Diamond change to both channels' scripts (its own spec, next).
- The measurement window (spec 0021): the owner chose on 2026-12-24 to restart it with the Story
  Diamond change; this spec is deployed together with it.

## Definition of Done
- [ ] `scripts/check` green
- [ ] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [ ] Criterion ↔ evidence table complete for CB-* **and** PB-*
- [ ] Spec moved to `specs/done/` (immutable there)
